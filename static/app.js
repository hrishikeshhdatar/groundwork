// Groundwork: the screen. It shows what the server decided and sends back what the rep chose.
const $ = (s, el = document) => el.querySelector(s);
const main = $("#main");
let boot = null, timer = null, current = null;

const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const link = (u) => (/^https?:\/\//.test(u || "") ? esc(u) : "");
const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;

async function api(path, method = "GET", body) {
  let r;
  try {
    r = await fetch(path, { method, headers: { "Content-Type": "application/json", "X-Groundwork": "1" }, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch { throw new Error("The app can't be reached. Check your connection and try again."); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Something in the form doesn't fit. Check it and try again.");
  return data;
}
// What was typed but not sent yet. It stays in this browser for a week, so a refresh loses nothing.
const kept = {
  get(k) { try { const x = JSON.parse(localStorage.getItem(`gw:${k}`)); return x && Date.now() - x.at < 6048e5 ? x.v : null; } catch { return null; } },
  set(k, v) { try { localStorage.setItem(`gw:${k}`, JSON.stringify({ at: Date.now(), v })); } catch { /* Full or blocked. Then it's kept only until the page closes. */ } },
  drop(k) { try { localStorage.removeItem(`gw:${k}`); } catch { /* Nothing was kept. */ } },
  tidy() { try { Object.keys(localStorage).filter((k) => k.startsWith("gw:") && kept.get(k.slice(3)) === null).forEach((k) => localStorage.removeItem(k)); } catch { /* Blocked. */ } },
};
const isTick = (el) => ["checkbox", "radio"].includes(el.type);
// Keeps a form's fields. "base" is what the server last said: if that has changed, the old typing no longer belongs to it.
function keepForm(form, key, base = "") {
  const els = () => [...form.elements].filter((el) => el.name && el.type !== "file");
  const old = kept.get(key), now = els();
  const fits = old && old.base === base && old.f.length === now.length && old.f.every(([n], i) => n === now[i].name);
  if (fits) old.f.forEach(([, v], i) => { if (isTick(now[i])) now[i].checked = v; else now[i].value = v; });
  else if (old) kept.drop(key);
  const save = () => kept.set(key, { base, f: els().map((el) => [el.name, isTick(el) ? el.checked : el.value]) });
  form.addEventListener("input", save); form.addEventListener("change", save);
  return !!fits;
}

let toastTimer;
function toast(text) { const t = $("#toast"); t.textContent = text; t.classList.add("show"); clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("show"), 5200); }
const attempt = (fn) => async (e) => { e?.preventDefault?.(); const b = e?.submitter || e?.currentTarget; if (b?.tagName === "BUTTON") b.disabled = true; try { await fn(e); } catch (x) { toast(x.message); } finally { if (b?.tagName === "BUTTON") b.disabled = false; } };
function go(path) { history.pushState({}, "", path); route(); }
function title(t) { document.title = t ? `${t} | Groundwork` : "Groundwork"; }
function when(t) { const s = Date.now() / 1000 - t; if (s < 60) return "just now"; if (s < 3600) return `${Math.floor(s / 60)} min ago`; if (s < 86400) return `${Math.floor(s / 3600)} h ago`; return new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" }); }

document.addEventListener("click", (e) => {
  const a = e.target.closest("a[data-go]");
  if (a && !e.metaKey && !e.ctrlKey && !e.shiftKey) { e.preventDefault(); go(a.getAttribute("href")); }
});
addEventListener("popstate", () => route());

async function route() {
  clearTimeout(timer); current = null;
  const path = location.pathname;
  document.querySelectorAll(".top nav a").forEach((a) => (a.getAttribute("href") === path || (path.startsWith("/bulk") && a.getAttribute("href") === "/")) ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  try {
    boot ||= await api("/api/boot");
    account();
    pump();
    const run = path.match(/^\/runs\/(\w+)$/);
    if (run) await runPage(run[1]);
    else if (path === "/bulk") { kept.set("mode", "many"); history.replaceState({}, "", "/"); await home(); }  // The old address of the list search.
    else if (path.startsWith("/bulk/")) await bulkList(path.slice(6));
    else if (path === "/dashboard") await dashboard();
    else if (path === "/do-not-contact") await contacts();
    else if (path === "/what-you-sell") { Object.assign(boot, await api("/api/boot")); sellerPage(); }
    else if (path === "/how-it-works") how();
    else if (path === "/accuracy") await accuracy();
    else if (path === "/team") await teamPage();
    else if (path.startsWith("/join/")) await joinPage(path.slice(6));
    else await home();
  } catch (x) { main.innerHTML = `<div class="sheet stack"><h1>This page can't be shown</h1><p>${esc(x.message)}</p><a class="btn" href="/" data-go>Start a new prospect</a></div>`; }
  const at = fresh && performance.getEntriesByType("navigation")[0]?.type === "reload" ? Number(sessionStorage.getItem(`at:${path}`)) || 0 : 0;
  fresh = false; scrollTo(0, at); tour();
}
let fresh = true;  // Only a refresh goes back to where you were on the page.
history.scrollRestoration = "manual";
addEventListener("pagehide", () => { try { sessionStorage.setItem(`at:${location.pathname}`, String(scrollY)); } catch { /* Blocked. */ } });
kept.tidy();

// Start ------------------------------------------------------------------------------------
function channelPicker(value = "auto") {
  return `<label>Kind of message<select name="channel"><option value="auto">Let the app suggest one</option>${Object.entries(boot.channels).filter(([k]) => k !== "followup").map(([k, v]) => `<option value="${k}"${k === value ? " selected" : ""}>${esc(v)}</option>`).join("")}</select></label>`;
}
// Step 1: what the rep sells. Step 2 starts with whatever is chosen here.
const NONE = { id: "none", kind: "Skip this", company: "", one_line: "You only get an opening line and a question, not a sales email. Choose Feedback, Hiring or Finance to see a full one.", problems: [] };
const sellerCalled = (id) => (id === "none" ? "no product" : boot.sellers.find((s) => s.id === id)?.company || "");
let describing = !!kept.get("describing");
const describe = (v) => { describing = v; if (v) kept.set("describing", 1); else kept.drop("describing"); };
const selling = () => { if (describing) throw new Error("Finish describing what you sell, or choose another option in step 1."); return boot.pick; };
function sellerStep(box) {
  const own = boot.sellers.find((s) => s.id === "own"), all = [...boot.sellers.filter((s) => s.id !== "own"), own || { id: "own", kind: "Your own", company: "", new: true }, NONE];
  const on = describing ? "own" : boot.pick, now = all.find((s) => s.id === on);
  const under = { own: own ? own.company : "Describe it in a sentence or two", none: "Opening line only, no pitch" };
  box.innerHTML = `<fieldset class="sellers"><legend>1. What are you selling?</legend><p class="small quiet">It decides which news counts as a reason to write.</p><div class="options">${all.map((s) => `<label class="option"><input type="radio" name="seller" value="${s.id}" ${s.id === on ? "checked" : ""}><span><b>${esc(s.id === "own" ? "Your own" : s.kind)}</b><span class="small quiet">${under[s.id] ? esc(under[s.id]) : `${esc(s.company)}, made up`}</span></span></label>`).join("")}</div></fieldset>
  ${describing ? `<form id="own" class="stack describe"><label>What do you sell, and who buys it?<textarea name="text" required minlength="30" placeholder="What it does, who it's for, and what they struggle with before they have it"></textarea></label><label class="short">Who signs the messages?<input name="sender" required maxlength="60" autocomplete="given-name" placeholder="Your first name"></label>
    <div class="row"><button class="btn" ${boot.keys.ai ? "" : "disabled"}>Use this</button><a class="btn plain" href="/what-you-sell" data-go>Fill in every detail by hand</a></div>${boot.keys.ai ? "" : '<p class="small quiet">Reading a description needs an AI key on this server.</p>'}</form>`
    : `<p class="chosen-seller">${esc(now.one_line)}${now.problems.length ? ` <span class="quiet">Looks for people with one of these problems: ${esc(now.problems.map((p) => p[0].toLowerCase() + p.slice(1)).join("; "))}.</span>` : ""}${on === "own" ? ' <a href="/what-you-sell" data-go>Change it</a>' : ""}</p>${on === "own" ? "" : `<label class="short gap-s">Your first name <span class="quiet">to sign the messages${on === "none" ? "" : ". Empty means Aarav, a made-up name"}</span><input id="signs" maxlength="60" autocomplete="given-name" value="${esc(boot.signs)}"></label>`}`}`;
  if ($("#signs")) $("#signs").onchange = attempt(async (e) => { Object.assign(boot, await api("/api/me", "PUT", { value: e.target.value })); toast(boot.signs ? `New messages are signed ${boot.signs}.` : "Your name is removed."); });
  box.querySelectorAll("[name=seller]").forEach((x) => x.onchange = attempt(async () => {
    if (x.value === "own" && !own) { describe(true); sellerStep(box); $("#own textarea").focus(); return; }
    try { Object.assign(boot, await api("/api/seller/pick", "POST", { value: x.value })); describe(false); } finally { sellerStep(box); }
    $(`[value="${boot.pick}"]`, box)?.focus({ preventScroll: true });
  }));
  const f = $("#own");
  if (f) {
    keepForm(f, "own");
    f.onsubmit = attempt(async () => {
      const read = await api("/api/seller/read", "POST", { text: f.text.value });
      await api("/api/seller", "PUT", { ...read, sender: f.sender.value });
      kept.drop("own"); describe(false); Object.assign(boot, await api("/api/boot")); sellerStep(box); toast("Done. Check how it was read under “Change it”.");
    });
  }
}

async function home() {
  title(""); current = "home";
  if (describing && boot.seller) describe(false);
  const { ai, search } = boot.keys;
  if (sessionStorage.getItem("prefill")) kept.set("mode", "one");
  main.innerHTML = `<h1>Find one good reason to write</h1>
  <p class="lede">Groundwork checks that it's the right person, looks for a proven reason to write, and drafts a message around it. If there is no good reason, it says so. <button type="button" class="btn plain inline" id="tourgo">Show me around</button></p>
  ${ai && search ? "" : `<p class="tip gap small">${!ai && !search ? "No AI or search key is set on this server, so live research is limited and no message can be written for people you type in." : !ai ? "No AI key is set on this server, so no message can be written for people you type in." : "No search key is set on this server, so live research covers podcasts, job boards and the company's own site only."} ${boot.hosted ? "To fix it, add the missing key in Vercel, under Settings, Environment Variables, and deploy again." : "To fix it, press Ctrl + C in Terminal, then run <b>bash start.sh keys</b>."} The examples work fully.</p>`}
  <section id="step1" class="sheet gap"></section>
  <section class="gap step2"><div class="head"><h2 id="whom">2. Who are you writing to?</h2></div><div class="switch" role="group" aria-labelledby="whom"><button data-mode="one">One person</button><button data-mode="many">Several people, a list or a file</button></div><div id="who"></div></section>`;
  sellerStep($("#step1"));
  $("#tourgo").onclick = () => tour(0);
  const show = async (mode) => {
    kept.set("mode", mode);
    main.querySelectorAll("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.mode === mode));
    if (mode === "many") await many(); else onePerson();
  };
  main.querySelectorAll("[data-mode]").forEach((b) => b.onclick = attempt(() => show(b.dataset.mode)));
  await show(kept.get("mode") === "many" ? "many" : "one");
}
const chosenMode = (m) => current === "home" && $(`[data-mode="${m}"]`)?.getAttribute("aria-pressed") === "true";

async function readProfile(file) {
  if (file.size > 4 * 1024 * 1024) throw new Error("This file is too big. The most is 4 MB.");
  const r = await fetch("/api/profile", { method: "POST", headers: { "X-Groundwork": "1", "Content-Type": "application/octet-stream" }, body: file });
  const out = await r.json().catch(() => ({})); if (!r.ok) throw new Error(out.detail || "The file couldn't be read."); return out;
}

function onePerson() {
  const given = sessionStorage.getItem("prefill"), pre = JSON.parse(given || "{}"); sessionStorage.removeItem("prefill");
  if (given) kept.drop("one");
  $("#who").innerHTML = `<div class="start"><form id="one" class="stack">
      <div class="pair"><label>Name <span class="quiet">or leave empty to see who fits</span><input name="name" autocomplete="off" value="${esc(pre.name)}" placeholder="First and last name"></label>
      <label>Job title <span class="quiet">as on your list</span><input name="role" autocomplete="off" value="${esc(pre.role)}"></label></div>
      <div class="pair"><label>Company <span class="quiet">if you know it</span><input name="company" autocomplete="off" value="${esc(pre.company)}"></label>
      <label>Company website <span class="quiet">optional</span><input name="website" autocomplete="off" value="${esc(pre.website)}" placeholder="company.com" inputmode="url"></label></div>
      <input type="hidden" name="linkedin" value="${esc(pre.linkedin)}">
      <details><summary>Add something only you can see (optional)</summary><label><span class="quiet">A line from a call, an email or an event. Public LinkedIn posts are looked up for you. What you add goes through the same checks as everything else.</span><textarea name="note">${esc(pre.note)}</textarea></label>
      <p class="small quiet gap-s">LinkedIn is searched for everybody. For somebody it shows little about, you can add their profile yourself: on the profile, choose More, then Save to PDF.</p><label class="btn file">Add a LinkedIn PDF<input type="file" id="profile" accept="application/pdf,.pdf"></label></details>
      <p class="small quiet">LinkedIn and the web are searched for every person. Without a website, the app lists everyone it finds with that name, and you choose.</p>
      ${channelPicker()}
      <div class="row"><button class="btn main">Start research</button><button type="button" class="btn plain hide" id="clear">Clear the form</button></div>
    </form>
  <section aria-labelledby="ex">
    <h3 id="ex">Or try a situation</h3>
    <p class="small quiet">Pages are saved, so these always work. The checks run for real. They sell Loopback unless it says otherwise, whatever you chose above.</p>
    <div class="gap-s">${boot.cases.map((c) => `<button class="example" data-case="${c.id}"><span class="what">${esc(c.situation)}</span><span class="who">${esc([c.prospect.name, c.prospect.role, c.prospect.company].filter(Boolean).join(", "))}${c.made_up ? ' <span class="badge">made up</span>' : ""}</span><span class="small quiet">${esc(c.expect)}</span></button>`).join("")}</div>
  </section></div>`;
  const one = $("#one"), back = keepForm(one, "one"), filled = () => $("#clear").classList.toggle("hide", !["name", "role", "company", "website", "note"].some((k) => one[k].value));
  if (given) one.dispatchEvent(new Event("change"));
  if (back && one.note.value) $("details", one).open = true;
  one.addEventListener("input", filled); filled();
  one.elements.name.addEventListener("input", () => { one.elements.linkedin.value = ""; });  // Another name is another profile.
  $("#profile").onchange = attempt(async (e) => {
    const file = e.target.files[0]; if (!file) return;
    const p = await readProfile(file).finally(() => { e.target.value = ""; });
    for (const k of ["name", "role", "company"]) if (p[k]) one[k].value = p[k];
    one.note.value = p.note; $("details", one).open = true; one.dispatchEvent(new Event("input", { bubbles: true })); one.dispatchEvent(new Event("change", { bubbles: true })); filled();
    toast(p.name && p.role ? "Read. Check the name and job, then start." : "Read, but not every field was clear. Fill in what's missing.");
  });
  $("#clear").onclick = () => { kept.drop("one"); onePerson(); $("#one").elements[0].focus(); };
  one.onsubmit = attempt(async (e) => { const f = Object.fromEntries(new FormData(e.target)); const { channel, ...prospect } = f; const made = await api("/api/runs", "POST", { prospect, channel, seller: selling() }); kept.drop("one"); go(`/runs/${made.id}`); });
  main.querySelectorAll("[data-case]").forEach((b) => b.onclick = attempt(async () => go(`/runs/${(await api("/api/runs", "POST", { case: b.dataset.case })).id}`)));
}

// Some hosts only work while a request is open. There, this page asks for the work and waits. It goes on whichever page is showing.
const driving = new Set();
let pumping;
async function drive(id, first) {
  if (!boot.held || driving.has(id) || driving.size >= (first ? 4 : 3)) return;
  driving.add(id);
  let worked = false;
  try { worked = (await api(`/api/runs/${id}/work`, "POST")).worked; } catch { /* The next look tries again. */ }
  if (!worked) await new Promise((ok) => setTimeout(ok, 1500));
  driving.delete(id);
  pump();
}
async function pump() {
  if (!boot?.held) return;
  clearTimeout(pumping);
  let open = [];
  try { open = (await api("/api/open")).open; } catch { pumping = setTimeout(pump, 6000); return; }
  open.forEach((id) => drive(id));
  clearTimeout(pumping);
  if (open.length) pumping = setTimeout(pump, 3000);
}

// Every live run searches LinkedIn through the search engine. The app itself never opens LinkedIn.
function linkedInCard(run) {
  const l = run.linkedin; if (!l || run.busy) return "";
  const p = l.profile, mine = (l.posts || []).filter((x) => x.kind === "post"), theirs = (l.posts || []).filter((x) => x.kind !== "post"), list = (xs) => `<ul class="log">${xs.slice(0, 5).map((x) => `<li><a href="${link(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title.replace(/^.*? on LinkedIn: /, ""))}</a><br><span class="small quiet">${x.date ? esc(new Date(x.date).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" })) : "No date"}</span></li>`).join("")}</ul>`;
  return `<section class="sheet" id="linkedin"><h2>On LinkedIn</h2>${l.down ? '<p class="gap-s">LinkedIn couldn\'t be searched this time. Everything else was.</p>' : `
  ${p ? `<p class="gap-s"><a href="${link(p.url)}" target="_blank" rel="noopener noreferrer"><b>${esc(p.name)}</b></a>${p.headline ? `<br>${esc(p.headline)}` : ""}</p>${p.here ? `<p class="small quiet">Says they work at ${esc(run.prospect.company)}.</p>` : p.company ? `<p class="why-not small">Their headline says ${esc(p.company)}, not ${esc(run.prospect.company)}. Check it before you write. It may also be a new name for the same company.</p>` : p.knows_company ? `<p class="small quiet">The profile mentions ${esc(run.prospect.company)}.</p>` : ""}` : `<p class="gap-s">No profile that fits ${esc(run.prospect.name)} at ${esc(run.prospect.company)} is public in the search engine.${l.others ? ` ${plural(l.others, "other person has", "other people have")} this name.` : ""}</p>`}
  <h3 class="gap-s">What they posted</h3>${mine.length ? list(mine) : '<p class="quiet">No public post of theirs was found. Many people post only to their own network, and that can\'t be seen from outside.</p>'}
  ${theirs.length ? `<h3 class="gap-s">What the company posted</h3>${list(theirs)}` : ""}`}
  <p class="small quiet gap-s">This is what the search engine publicly shows, and it can be weeks old. ${onLinkedIn(run)}</p></section>`;
}

function onLinkedIn(run) {
  const p = run.prospect;
  if (!p.name || boot.cases.find((c) => c.id === run.case)?.made_up) return "";
  return `<a class="small" href="https://www.linkedin.com/search/results/people/?keywords=${encodeURIComponent([p.name, p.company].filter(Boolean).join(" "))}" target="_blank" rel="noopener noreferrer">Find on LinkedIn<span class="offscreen"> (opens in a new tab)</span></a>`;
}

// One run ----------------------------------------------------------------------------------
async function runPage(id) {
  current = id;
  let last = "";
  const tick = async () => {
    let run;
    try { run = await api(`/api/runs/${id}`); } catch (x) { if (last) { toast(x.message); timer = setTimeout(tick, 3000); return; } throw x; }
    if (current !== id) return;
    const now = JSON.stringify(run);
    if (now !== last) { drawRun(run); last = now; }
    if (run.busy) { drive(id, true); timer = setTimeout(tick, boot.held ? 900 : 450); }
  };
  await tick();
}
const refresh = () => runPage(current);

function drawRun(run) {
  const p = run.prospect, per = run.person;
  title(p.name || p.company);
  const active = Object.values(run.steps).find((s) => s.state === "working");
  const steps = boot.steps.map(([k, label]) => { const s = run.steps[k]; return `<li class="${s.state}"${s.state === "working" ? ' aria-current="step"' : ""}><b>${esc(label)}</b>${s.result ? `<span>${esc(s.result)}</span>` : s.state === "working" ? "<span>Working on it</span>" : ""}${s.ms > 400 && s.state !== "waiting" && k !== "review" ? `<span>${(s.ms / 1000).toFixed(1)} s</span>` : ""}</li>`; }).join("");
  const done = ["ready", "approved"].includes(run.status) && run.drafts[run.channel];
  const how = run.mode === "saved" ? `Saved example${run.ai === "saved" ? ", with written answers standing in for the AI" : run.ai === "live" ? ", read by the live AI" : ""}` : "Live";
  main.innerHTML = `<div class="run${run.busy ? "" : " over"}"><aside class="steps" aria-label="Steps"><ol>${steps}</ol></aside><div class="stack">
    <div class="head"><div><h1>${esc(p.name || p.company)}</h1><p class="quiet">${[esc([(per && per.role) || p.role, p.company].filter(Boolean).join(", ")), run.seller.company ? `<span class="nowrap">Selling ${esc(run.seller.company)}</span>` : run.seller.id === "none" ? "No product chosen" : ""].filter(Boolean).join(". ")}${run.site_found ? `. <span class="small">Website found by the app: ${esc(p.website)}</span>` : ""}</p>${run.linkedin?.profile ? `<a class="small" href="${link(run.linkedin.profile.url)}" target="_blank" rel="noopener noreferrer">LinkedIn profile</a>` : onLinkedIn(run)}</div><span class="badge">${esc(how)}</span></div>
    ${run.busy ? liveView(run, active) : ""}
    ${run.status === "failed" ? `<section class="sheet stack"><h2>It stopped</h2><p>${esc(run.headline)}</p><button class="btn main" id="retry">Try again</button></section>` : ""}
    ${run.batch ? `<p class="small row fromlist"><a href="/bulk/${run.batch.id}" data-go>Back to ${esc(run.batch.title)}</a>${run.busy ? "" : '<button class="btn plain" id="nextup">Next one that needs you</button>'}</p>` : ""}
    ${["paused", "found"].includes(run.status) ? `<section class="sheet stack"><h2>${esc(run.headline)}</h2><p>${run.status === "found" ? "You asked to check the person only. Nothing has been researched or written yet." : "You paused the list before its turn came."}</p><button class="btn main" id="carry">${run.status === "found" ? "Look for a reason to write" : "Carry on with this one"}</button></section>` : ""}
    ${run.looked && !run.busy && run.looked.new !== undefined ? `<p class="tip">Second look. ${run.looked.new ? `${plural(run.looked.new, "page")} ${run.looked.new === 1 ? "is" : "are"} new` : "Nothing new has been published"} since ${when(run.looked.at)}. <a href="/runs/${esc(run.looked.from)}" data-go>See the first look</a></p>` : ""}
    ${run.owner ? `<p class="tip"><b>${esc(run.owner)}'s run.</b> ${run.asked ? `${esc(run.asked.by)} asked for your approval ${esc(when(run.asked.at))}. Approve it, change it, or send it back.` : "You can read it, edit the message and approve it."}</p>` : ""}
    ${!run.owner && run.asked ? `<p class="tip"><b>Waiting for a manager.</b> You asked ${esc(when(run.asked.at))}. If you change the message, ask again.</p>` : ""}
    ${!run.owner && run.sent_back ? `<p class="tip"><b>${esc(run.sent_back.by)} sent this back.</b> ${esc(run.sent_back.why || "No reason was given.")}</p>` : ""}
    ${run.question ? question(run) : ""}
    ${run.status === "rejected" ? `<section class="sheet stack"><h2>${esc(run.headline)}</h2><a class="btn" href="/" data-go>Next prospect</a></section>` : ""}
    ${run.notice ? `<p class="tip">${esc(run.notice)}</p>` : ""}
    ${run.stale ? `<section class="sheet ask"><h2>This was checked more than a week ago</h2><p class="lede">People change jobs and news breaks. Check it again before you approve it.</p><button class="btn main gap" id="recheck">Check again</button></section>` : ""}
    ${done ? desk(run) : ""}
    ${!run.busy ? nearer(run) : ""}
    ${!run.busy && run.hooks.length ? hooksList(run) : ""}
    ${linkedInCard(run)}
    ${!run.busy && per ? identity(run) : ""}
    ${!run.busy && ["ready", "approved", "held", "question", "stopped"].includes(run.status) && (run.pick || run.hooks.length) && !run.owner ? otherSellers(run) : ""}
    ${!run.busy && run.working_ms > 500 ? `<p class="small quiet">${spent(run)}</p>` : ""}
    ${!run.busy ? `<details class="sheet"><summary>Everything that happened</summary><ul class="log">${boot.steps.flatMap(([k, label]) => run.steps[k].log.map((l) => `<li class="${esc(l.tone)}"><b>${esc(label)}</b> ${esc(l.text)}</li>`)).join("")}${run.history.map((h) => `<li><b>${esc(h.who)}</b> ${esc(h.what)}, ${esc(when(h.at))}</li>`).join("")}</ul></details>
    ${run.owner ? "" : '<button class="btn plain" id="delete">Delete this run</button>'}` : ""}
  </div></div>`;
  wire(run);
}

const spent = (run) => { const u = run.used || {}; return `This took ${Math.round(run.working_ms / 1000)} s${u.searches || u.ai ? `, ${plural(u.searches || 0, "web search", "web searches")} and ${plural(u.ai || 0, "AI answer")}${u.tokens ? `, about ${Math.round(u.tokens / 1000)} thousand tokens` : ""}` : run.mode === "saved" ? " and no web searches, because the pages are saved" : ""}.`; };

function otherSellers(run) {
  const rest = [...boot.sellers, NONE].filter((s) => s.id !== run.seller.id);
  return `<section class="sheet"><h2>Would someone selling something else write to them?</h2><p class="small quiet">The same person, judged from the start for another seller. This run stays as it is.${run.mode === "live" ? " It uses one live search." : ""}</p><div class="row gap-s">${rest.map((s) => `<button class="btn" data-again="${s.id}">${s.id === "none" ? "Without a product" : `${esc(s.company)}, ${esc(s.id === "own" ? "your own" : s.kind.toLowerCase())}`}</button>`).join("")}</div></section>`;
}

function liveView(run, s) {
  const k = Object.keys(run.steps).find((x) => run.steps[x] === s);
  const label = boot.steps.find(([x]) => x === k)?.[1] || "Waiting for a free place";
  return `<section class="sheet" aria-live="polite"><h2>${esc(label)}</h2><ul class="log">${(s?.log || []).map((l) => `<li class="${esc(l.tone)}">${esc(l.text)}</li>`).join("") || '<li class="quiet">Starting</li>'}</ul></section>
  ${boot.steps.filter(([x]) => x !== k && run.steps[x].log.length && ["done"].includes(run.steps[x].state)).reverse().map(([x, l]) => `<section class="then"><h3>${esc(l)}</h3><ul class="log">${run.steps[x].log.map((m) => `<li class="${esc(m.tone)}">${esc(m.text)}</li>`).join("")}</ul></section>`).join("")}`;
}

function question(run) {
  const q = run.question, canPaste = q.kind === "held";
  return `<section class="sheet ask"><h2>${esc(q.title)}</h2><p class="lede">${esc(q.text)}</p>
    ${q.again && run.status === "held" ? `<div class="row gap">${run.watch ? `<span>On your watch list. Worth another look after ${day(run.watch.on)}.</span><button class="btn plain" data-do="unwatch">Stop watching</button>` : run.history.some((h) => h.what === "Looked again") ? "<span>You've looked again since.</span>" : '<button class="btn" data-do="watch">Put back on the watch list</button>'}<button class="btn plain" data-do="look">Look again now</button></div>` : ""}
    ${q.options.length ? `<div class="choices">${q.options.map((o) => `<button class="choice" data-answer="${esc(o.id)}"><b>${esc(o.label)}</b><span>${esc(o.detail)}</span>${o.quote ? `<span class="said">“${esc(o.quote)}”</span>` : ""}</button>${link(o.url) ? `<a class="small see" href="${link(o.url)}" target="_blank" rel="noopener noreferrer" aria-label="See the source for ${esc(o.label)}">See the source</a>` : ""}`).join("")}</div>` : ""}
    ${q.kind === "where" ? `${link(q.url) ? `<p class="gap-s"><a href="${link(q.url)}" target="_blank" rel="noopener noreferrer">Open the LinkedIn profile</a></p>` : ""}<form id="where" class="stack gap"><label>${q.options.length > 1 ? "Somewhere else" : "Company or college"}<input name="text" required maxlength="80" autocomplete="off"></label><button class="btn main">They work here now</button></form>` : ""}
    ${q.kind === "which" && onLinkedIn(run) ? `<p class="small quiet gap-s">Want to look yourself? ${onLinkedIn(run)}</p>` : ""}
    ${canPaste ? noteForm() : ""}</section>`;
}
const day = (d) => new Date(d).toLocaleDateString(undefined, { day: "numeric", month: "long" });
const noteForm = () => `<form id="note" class="stack gap"><label>Paste something the app couldn't see<textarea name="text" required placeholder="A line from a call, an email or an event"></textarea></label><button class="btn">Judge this too</button></form>`;

function identity(run) {
  const d = run.person;
  const rows = [];
  if (d.team_url) rows.push([d.listed, d.listed ? `Listed as ${d.role} on the company's own page` : "Not shown on the company's team page", d.team_url, d.hidden ? "The name is still in the page's code, hidden from visitors" : ""]);
  if (d.last_seen) rows.push([null, `An archived copy showed them on ${new Date(d.last_seen.date).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" })}`, d.last_seen.url, d.last_seen.role]);
  const say = { works_there: "says they work there", left: "says they left", leaving: "says they're leaving", died: "reports a death", other_person: "is about somebody else with this name" };
  d.claims.forEach((c) => rows.push([c.status === "works_there" ? (c.independent && c.date ? true : null) : c.status === "other_person" ? null : false, `${c.publisher} ${say[c.status]}`, c.url, [c.date || "no date, so it doesn't count", c.independent ? "independent" : c.why_not, c.quote ? `“${c.quote}”` : ""].filter(Boolean).join(". ")]));
  const canJudge = ["confirmed", "vouched"].includes(d.verdict);
  return `<details class="sheet" ${run.status === "question" ? "open" : ""}><summary>${canJudge ? "Why we think this is the right person" : "What the sources say about this person"}</summary><ul class="log">${rows.map(([ok, t, u, more]) => `<li class="${ok === true ? "good" : ok === false ? "bad" : ""}">${link(u) ? `<a href="${link(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>` : esc(t)}${more ? `<br><span class="small quiet">${esc(more)}</span>` : ""}</li>`).join("") || "<li>No source mentions them.</li>"}</ul>
    ${canJudge ? `<div class="row gap"><span class="small">Did you check it yourself?</span><button class="btn plain" data-feedback="right" ${run.feedback === "right" ? "disabled" : ""}>${run.feedback === "right" ? "Marked as right" : "Right person"}</button><button class="btn plain" data-feedback="wrong" ${run.feedback === "wrong" ? "disabled" : ""}>${run.feedback === "wrong" ? "Marked as wrong" : "Wrong person"}</button></div>` : ""}</details>`;
}

// The message as it's sent. The server puts it together, so what is copied, exported and saved is the same.
function plainText(run, subject = true) {
  const d = run.drafts[run.channel];
  return (subject && d.subject ? `Subject: ${d.subject}\n\n` : "") + d.full;
}

// What they said, then the guess and what we do, then the question. Around it the greeting and the signature.
function letter(channel, d, lines) {
  const f = d.frame, paras = channel === "email" && lines.length > 2 ? [lines.slice(0, 1), lines.slice(1, -1), lines.slice(-1)] : [lines];
  const body = paras.map((p) => p.join(" "));
  if (channel === "li_note") body[0] = `${esc(f.hello)} ${body[0]}`; else if (f.hello) body.unshift(esc(f.hello));
  return `${d.subject ? `<p class="subject"><span class="small quiet">Subject</span> ${esc(d.subject)}</p>` : ""}${body.map((x) => `<p>${x}</p>`).join("")}${f.bye.length ? `<p>${f.bye.map(esc).join("<br>")}</p>` : ""}${f.out ? `<p class="small quiet">${esc(f.out)}</p>` : ""}`;
}

async function toClipboard(words) {
  try { await navigator.clipboard.writeText(words); return; } catch { /* Some browsers refuse. The old way still works. */ }
  const box = Object.assign(document.createElement("textarea"), { value: words, readOnly: true });
  box.className = "offscreen"; document.body.append(box); box.select();
  const ok = document.execCommand("copy"); box.remove();
  if (!ok) throw new Error("Your browser didn't allow copying. Select the message and copy it by hand.");
}

function desk(run) {
  const d = run.drafts[run.channel], h = run.hooks.find((x) => x.id === d.hook), c = run.channel;
  const short = { email: "Email", li_note: "LinkedIn note", li_message: "LinkedIn message", followup: "Follow-up", call: "Call opener" };
  const tabs = Object.entries(boot.channels).map(([k]) => `<button role="tab" aria-selected="${k === c}" data-channel="${k}" ${k === "followup" && !run.followup ? 'disabled title="Needs a second hook that passed"' : run.owner && k !== c ? "disabled" : ""}>${short[k]}</button>`).join("");
  const body = d.sentences.map((s) => s.source === d.hook ? `<mark data-link>${esc(s.text)}</mark>` : /^S\d/.test(s.source || "") ? `<span class="sold" title="From what you said about your product">${esc(s.text)}</span>` : esc(s.text));
  const bad = d.checks.filter((x) => !x.ok), ok = d.checks.filter((x) => x.ok), approved = run.status === "approved";
  return `${coworkers(run)}${nearby(run)}<div class="desk"><section aria-label="Message"><div class="tabs" role="tablist">${tabs}</div><div class="sheet">
    ${run.advice ? `<p class="small quiet">${run.advice.channel === c ? "Suggested. " : `The app suggested: ${esc(boot.channels[run.advice.channel])}. `}${esc(run.advice.why)}</p>` : ""}
    ${run.seller.id === "none" ? '<p class="tip small gap">This only opens a conversation. You skipped what you sell, so it can\'t say why you\'re writing. For a full sales email, run it for a seller below.</p>' : ""}
    ${!approved && !run.owner && run.seller.id !== "own" && ["email", "followup"].includes(c) && !d.frame.bye.length ? `<form id="sign" class="row gap-s"><label>Nobody signs this yet. Your first name<input name="value" required maxlength="60" autocomplete="given-name"></label><button class="btn">Sign it</button></form>` : ""}
    <div class="letter gap" id="letter">${letter(c, d, body)}</div>
    <form id="editor" class="stack hide">${d.subject || ["email", "followup"].includes(c) ? `<label>Subject<input name="subject" value="${esc(d.subject)}"></label>` : ""}<label>Message<textarea name="text" rows="8">${esc(d.sentences.map((s) => s.text).join(" "))}</textarea></label>${d.frame.hello ? `<p class="small quiet">“${esc(d.frame.hello)}”${d.frame.bye.length ? ' and the signature are added for you. Change the signature under <a href="/what-you-sell" data-go>What you sell</a>.' : " is added for you."}</p>` : ""}<label class="tick"><input type="checkbox" name="vouched"><span>I added facts the app can't see, and I vouch for them</span></label><div id="live"></div><div class="row"><button class="btn main">Save changes</button><button type="button" class="btn plain" id="cancel">Cancel</button></div></form>
    <div class="actions stack" id="actions">
      ${run.care && !approved ? `<div class="tip"><b>Handle with care.</b> ${run.care.news.map((n) => `${esc(n.what)}, ${esc(n.when)}`).join(". ")}. The message stays off it and avoids words that would hurt.<label class="tick gap"><input type="checkbox" id="read"><span>I've read the message with this in mind</span></label></div>` : ""}
      ${approved ? `<p><b>Approved.</b> The app sends nothing. Copy it and send it yourself.</p><div class="row"><button class="btn main" id="copy">Copy draft</button>${["email", "followup"].includes(c) ? `<a class="btn" id="gmail" target="_blank" rel="noopener noreferrer" href="https://mail.google.com/mail/?view=cm&fs=1&su=${encodeURIComponent(d.subject)}&body=${encodeURIComponent(plainText(run, false))}">Open in Gmail</a><a class="btn" id="mail" href="mailto:?subject=${encodeURIComponent(d.subject)}&body=${encodeURIComponent(plainText(run, false))}">Open in mail app</a>` : ""}${run.crm && !run.owner ? `<button class="btn" id="crm"${d.in_crm ? " disabled" : ""}>${d.in_crm ? "Saved to HubSpot" : "Save to HubSpot"}</button>` : ""}<button class="btn plain" id="reopen">Change it</button></div>${d.approved_by ? `<p class="small quiet">Approved by ${esc(d.approved_by)}.</p>` : ""}<div class="row gap replies${run.owner ? " hide" : ""}"><b>What came back?</b>${[["yes", "Interested"], ["no", "A no"], ["none", "No answer"]].map(([k, l]) => `<button class="btn${d.reply?.value === k ? " main" : ""}" data-reply="${k}" aria-pressed="${d.reply?.value === k}">${l}</button>`).join("")}</div>`
      : `${run.owner ? `<div class="row"><button class="btn main" id="approve">Approve</button><button class="btn" id="edit">Edit</button></div>${run.asked ? '<form id="back" class="stack"><label>Or send it back <span class="quiet">and say what should change</span><input name="text" maxlength="300"></label><button class="btn">Send back</button></form>' : ""}` : `<div class="row"><button class="btn main" id="approve"${run.gate && run.asked ? " disabled" : ""}>${run.gate ? (run.asked ? "Waiting for approval" : "Ask for approval") : "Approve"}</button>${run.gate ? "" : '<button class="btn" id="copy">Copy draft</button>'}<button class="btn" id="edit">Edit</button><button class="btn plain" id="ask">Ask for a change</button><button class="btn plain" id="reject">Turn down</button></div>`}
      <form id="change" class="stack hide"><label>What should change?<input name="text" required maxlength="400" placeholder="Shorter, and ask about the timing"></label><button class="btn">Rewrite it</button></form>
      <form id="no" class="stack hide"><label>Why? <span class="quiet">optional. Later drafts learn from it</span><input name="text" maxlength="120"></label><div class="row"><button class="btn">Turn down</button><button type="button" class="btn plain" id="optout">They asked not to be contacted</button></div></form>`}
    </div></div></section>
    <section class="stack" aria-label="Evidence"><div class="sheet" id="proof"><h2>What it rests on</h2><p class="quote"><mark data-link>“${esc(h.quote)}”</mark></p>${h.english ? `<p><b>In English.</b> ${esc(h.english.replace(/([^.!?])$/, "$1."))} <span class="small quiet">Translated by the AI. If you don't read the language, have someone check it before you send.</span></p>` : ""}
      <p>${esc(h.level_name)}, ${esc(h.when)}. ${link(h.url) ? `<a href="${link(h.url)}" target="_blank" rel="noopener noreferrer">${esc(h.source_title)}</a>` : esc(h.source_title)}</p>
      <p class="gap"><b>Why it matters to them.</b> ${esc(h.why)}</p>${h.via_search ? '<p class="small quiet gap">The words were checked against the copy the search engine keeps of this page.</p>' : ""}</div>
    <div class="sheet"><h2>${bad.length ? `${plural(bad.length, "check")} to look at` : `All ${ok.length} checks passed`}</h2><ul class="checks gap">${bad.map((x) => `<li class="no">${esc(x.label)}<span>${esc(x.problem)}${x.fix ? ` ${esc(x.fix)}` : ""}</span></li>`).join("")}${ok.map((x) => `<li>${esc(x.label)}</li>`).join("")}</ul>${d.edited ? '<p class="small quiet gap">You edited this message. Code checked your version. The second reader hasn\'t seen it.</p>' : d.rewrites ? `<p class="small quiet gap">${d.rewrites === 1 ? "The first version was turned down and written again." : `${d.rewrites} earlier versions were turned down.`}</p>` : ""}</div></section></div>${beside(run)}`;
}

// True things around the prospect that can still make a message wrong.
function nearby(run) {
  const c = run.changed, u = run.uses, src = (x) => (link(x.url) ? `<a href="${link(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a>` : esc(x.title));
  return `${c ? `<div class="tip"><b>${esc(run.prospect.company)} ${esc(c.what)}, ${esc(c.when)}.</b> ${src(c)}. Company news from before that was turned down. Check that the name ${esc(run.prospect.company)} is still in use before you send.</div>` : ""}${u ? `<div class="tip"><b>They already use ${esc(u.product)}, which does a similar job.</b> ${src(u)}, ${esc(u.when)}. The message doesn't name it, and doesn't act as if they had nothing.</div>` : ""}`;
}

// People at one company talk to each other.
function coworkers(run) {
  const all = run.colleagues || [], s = run.shared; if (!all.length) return "";
  const mine = run.hooks.find((h) => h.id === run.pick).points.total, sent = all.find((c) => c.approved), better = all.reduce((a, b) => (b.points > a.points ? b : a)), same = all.find((c) => c.same);
  const who = (c) => `<a href="/runs/${esc(c.id)}" data-go>${esc(c.name)}</a>`;
  return `<div class="tip"><b>You're also writing to ${all.map((c) => `${who(c)}${c.role ? `, ${esc(c.role)}` : ""}`).join(" and ")} at ${esc(run.prospect.company)}.</b>
  ${same ? `${who(same)} gets the same reason, and two people with the same message will notice. Use another reason below, or write to one of them.` : s?.avoided ? `${esc(s.name)} already gets “${esc(s.headline)}”, so this message uses a different reason.` : "Each message uses a different reason."}
  ${sent ? `The message to ${who(sent)} is already approved, so wait for that answer first.` : better.points > mine ? `Write to ${who(better)} first. That reason is stronger, with ${better.points} points against ${mine}.` : `Write to ${esc(run.prospect.name)} first and wait for the answer. This is the stronger reason.`}</div>`;
}

// The same model, the same product, and nothing else to go on.
function beside(run) {
  if (run.owner || run.seller.id === "none" || !["email", "li_message"].includes(run.channel) || (!run.plain && !boot.keys.ai)) return "";
  const p = run.plain, d = run.drafts[run.channel];
  if (!p) return '<section class="sheet" id="beside"><h2>Is the research worth it?</h2><p class="quiet small">See what the same AI writes when it gets only the name, the job and your product.</p><div class="row gap"><button class="btn" id="plain">Write the plain version</button></div></section>';
  const paras = [[]]; p.parts.forEach((x) => { paras.at(-1).push(x); if (x.end) paras.push([]); });
  const n = p.parts.filter((x) => x.why).length, ours = d.checks.filter((c) => !c.ok).length;
  return `<section id="beside"><h2>The same AI, without the research</h2><div class="two gap"><div class="sheet"><h3>Plain AI email</h3><p class="small quiet">${n ? `${plural(n, "sentence")} marked by the same rules` : "Nothing in it breaks a rule. It still has no reason to write to this person"}</p><div class="letter gap"><p class="subject">${esc(p.subject)}</p>${paras.filter((x) => x.length).map((x) => `<p>${x.map((s) => (s.why ? `<span class="fault">${esc(s.text)}</span> <span class="fault-why">${esc(s.why)}</span>` : esc(s.text))).join(" ")}</p>`).join("")}</div></div>
  <div class="sheet"><h3>This app</h3><p class="small quiet">${ours ? `${plural(ours, "check")} to look at` : "Every fact has a source"}</p><div class="letter gap">${letter(run.channel, d, d.sentences.map((s) => esc(s.text)))}</div></div></div>
  <details class="small gap"><summary>What the plain version was asked</summary><p class="gap pre">${esc(p.asked)}</p><p class="quiet">Same model, same product. It got no sources and no rules, and nothing in its answer was changed.</p></details></section>`;
}

// A chief executive rarely has the problem on their own desk.
function nearer(run) {
  const c = run.closer; if (!c || run.owner || !["ready", "held", "approved"].includes(run.status)) return "";
  const first = run.prospect.name.split(" ")[0];
  return `<section class="sheet"><h2>${c.boss ? "Somebody nearer to the problem" : "Somebody else there"}</h2><p class="small quiet">${c.boss ? `${esc(first)} runs the whole company, so this problem sits on somebody else's desk. People who have it every day answer more often.` : `There's no good reason to write to ${esc(first)}. One of these may have the problem you solve.`}</p>
  ${c.people.length ? `<ul class="people gap">${c.people.map((p, i) => `<li><div><b>${esc(p.name)}</b><br><span>${esc(p.role)}</span><br><span class="small quiet">${link(p.url) ? `<a href="${link(p.url)}" target="_blank" rel="noopener noreferrer">${esc(p.seen)}</a>` : esc(p.seen)}</span></div><button class="btn" data-switch="${i}">Research ${esc(p.name.split(" ")[0])}</button></li>`).join("")}</ul><p class="small quiet gap-s">A name here is a lead, not proof. Each one goes through every check, and uses one live search.</p>` : c.looked ? '<p class="gap-s">Nobody was found who clearly works there and runs this.</p>' : ""}
  ${!c.looked ? `<div class="row gap"><button class="btn" id="closer">${c.people.length ? "Look for more" : "Find out who runs this"}</button></div>` : ""}</section>`;
}

function hooksList(run) {
  const chosen = run.hooks.filter((h) => !h.failed).length;
  return `<section><h2>${chosen ? "Every hook it considered" : "What it found, and why none of it is good enough"}</h2><p class="small quiet">${plural(chosen, "hook")} passed, ${run.hooks.length - chosen} turned down. Points are out of 100, and ${run.seller.enough} is the least.${run.seller.id === "none" ? " You skipped what you sell, so they count only the person, how personal it is and how fresh." : ""}</p>
  <ol class="hooks" >${run.hooks.map((h) => `<li class="${h.failed ? "out" : ""} ${h.id === run.pick ? "chosen" : ""}"><div class="pts">${h.points.total}<small>points</small></div><div><h3>${esc(h.headline)}</h3><p class="small quiet">${esc(h.level_name)}, ${esc(h.when)}, ${esc(h.publisher)}</p>${h.failed ? `<p class="why-not small">${esc(h.failed.why)}</p>` : ""}
    <details class="small"><summary>Show the evidence</summary>${h.quote ? `<p class="quote">“${esc(h.quote)}”</p>${h.english ? `<p><b>In English.</b> ${esc(h.english)}</p>` : ""}` : '<p class="gap">The words aren\'t shown, because this is private.</p>'}${link(h.url) ? `<p><a href="${link(h.url)}" target="_blank" rel="noopener noreferrer">${esc(h.source_title)}</a></p>` : ""}
    <div class="parts">${[["relevance", "Matters to their job"], ["fit", "Leads to what you sell"], ["closeness", "How personal"], ["freshness", "How fresh"]].filter(([k]) => k !== "fit" || run.seller.id !== "none").map(([k, l]) => `<div><b>${h.points[k]}</b>${l}</div>`).join("")}</div>
    <ul class="checks">${h.gates.map((g) => `<li class="${g.ok ? "" : "no"}">${esc(g.label)}</li>`).join("")}</ul></details></div>
    <div class="row">${!h.failed && h.id !== run.pick && run.status === "ready" && !run.owner ? `<button class="btn" data-pick="${h.id}">Use this one</button>` : h.id === run.pick ? '<span class="badge">In use</span>' : ""}</div></li>`).join("")}</ol>
  ${run.status === "ready" && !run.owner ? `<details class="sheet gap"><summary>Know something the app couldn't see?</summary>${noteForm()}</details>` : ""}</section>`;
}

function wire(run) {
  const id = run.id, post = (a, b = {}) => api(`/api/runs/${id}/${a}`, "POST", b), on = (s, f) => { const el = $(s); if (el) el.onclick = attempt(f); };
  const again = () => { clearTimeout(timer); return refresh(); };
  main.querySelectorAll("[data-answer]").forEach((b) => b.onclick = attempt(async () => { const r = await post("answer", { option: b.dataset.answer }); if (r.prefill) { sessionStorage.setItem("prefill", JSON.stringify(r.prefill)); go("/"); toast(r.say || "Add what you know about their new job."); } else if (r.id !== id) go(`/runs/${r.id}`); else await again(); }));
  if ($("#sign")) $("#sign").onsubmit = attempt(async (e) => { await post("sign", { value: e.target.elements.value.value }); if (boot) boot.signs = e.target.elements.value.value; await again(); });
  if ($("#where")) $("#where").onsubmit = attempt(async (e) => { await post("answer", { option: "where", text: e.target.elements.text.value }); await again(); });
  main.querySelectorAll("[data-channel]").forEach((b) => b.onclick = attempt(async () => { if (b.dataset.channel !== run.channel) { await post("write", { channel: b.dataset.channel }); await again(); } }));
  main.querySelectorAll("[data-again]").forEach((b) => b.onclick = attempt(async () => go(`/runs/${(await post("again", { value: b.dataset.again })).id}`)));
  main.querySelectorAll("[data-pick]").forEach((b) => b.onclick = attempt(async () => { await post("pick", { option: b.dataset.pick }); await again(); }));
  main.querySelectorAll("[data-feedback]").forEach((b) => b.onclick = attempt(async () => { await post("feedback", { value: b.dataset.feedback }); toast("Noted. It counts on the dashboard."); await again(); }));
  main.querySelectorAll("[data-link]").forEach((m) => { const set = (v) => main.querySelectorAll("[data-link]").forEach((x) => x.classList.toggle("hot", v)); m.onmouseenter = () => set(true); m.onmouseleave = () => set(false); });
  main.querySelectorAll("[data-do]").forEach((b) => b.onclick = attempt(async () => { const r = await post(b.dataset.do); if (r.id !== id) go(`/runs/${r.id}`); else await again(); }));
  main.querySelectorAll("[data-reply]").forEach((b) => b.onclick = attempt(async () => { const on = b.getAttribute("aria-pressed") === "true"; await post("reply", { value: on ? "" : b.dataset.reply }); await again(); }));
  on("#crm", async () => { await post("crm"); toast("Saved to HubSpot as a note. Nothing was sent to them."); await again(); });
  on("#closer", async () => { await post("closer"); await again(); });
  main.querySelectorAll("[data-switch]").forEach((b) => b.onclick = attempt(async () => go(`/runs/${(await post("switch", { option: b.dataset.switch })).id}`)));
  const back = $("#back"); if (back) back.onsubmit = attempt(async () => { await post("sendback", { text: back.text.value }); toast("Sent back."); go("/team"); });
  on("#plain", async () => { await post("plain"); await again(); });
  on("#recheck", async () => { await post("recheck"); await again(); });
  on("#retry", async () => { await post("retry"); await again(); });
  on("#delete", async () => { if (confirm("Delete this run? It can't be brought back.")) { await api(`/api/runs/${id}`, "DELETE"); go("/dashboard"); } });
  on("#approve", async () => { await post("approve", { value: $("#read")?.checked ? "read" : "" }); await again(); });
  on("#carry", async () => { await post("carry"); await again(); });
  on("#nextup", async () => { const next = nextWaiting((await api(`/api/bulk/${run.batch.id}`)).runs, run.id); if (next) go(`/runs/${next.id}`); else { toast("Nothing else on this list needs you."); go(`/bulk/${run.batch.id}`); } });
  on("#reopen", async () => { await post("reopen"); await again(); });
  on("#ask", () => { $("#change").classList.toggle("hide"); $("#no").classList.add("hide"); $("#change input").focus(); });
  on("#reject", () => { $("#no").classList.toggle("hide"); $("#change").classList.add("hide"); $("#no input").focus(); });
  on("#optout", async () => { await post("optout", { text: $("#no").text.value }); toast("Added to the do-not-contact list."); await again(); });
  on("#copy", async () => {
    if (run.stale) throw new Error("This was checked more than a week ago. Check it again before you copy it.");
    if ($("#read") && !$("#read").checked) throw new Error("There's bad news at this company. Tick that you've read the message with it in mind, then copy it.");
    const bad = run.status === "approved" ? [] : run.drafts[run.channel].checks.filter((c) => !c.ok && c.hard);
    if (bad.length) throw new Error(`Not copied yet. ${bad[0].problem}`);
    await toClipboard(plainText(run));
    toast(run.status === "approved" ? "Draft copied." : "Draft copied. Approve it too, so the dashboard counts it.");
  });
  // Opens again whatever was half written before a refresh.
  const reopen = (form, name) => { if (keepForm(form, `${id}:${name}`) && form.text.value.trim()) { form.classList.remove("hide"); const d = form.closest("details"); if (d) d.open = true; } };
  const done = (name) => kept.drop(`${id}:${name}`);
  const note = $("#note"); if (note) { reopen(note, "note"); note.onsubmit = attempt(async () => { await post("note", { text: note.text.value }); done("note"); await again(); }); }
  const ch = $("#change"); if (ch) { reopen(ch, "change"); ch.onsubmit = attempt(async () => { await post("write", { channel: run.channel, text: ch.text.value }); done("change"); await again(); }); }
  const no = $("#no"); if (no) { reopen(no, "no"); no.onsubmit = attempt(async () => { await post("reject", { text: no.text.value }); done("no"); await again(); }); }
  const read = $("#read"); if (read) { const say = plainText(run); read.checked = kept.get(`${id}:read`) === say; read.onchange = () => (read.checked ? kept.set(`${id}:read`, say) : kept.drop(`${id}:read`)); }
  const ed = $("#editor");
  if (ed) {
    const show = (v) => { ed.classList.toggle("hide", !v); $("#letter").classList.toggle("hide", v); $("#actions").classList.toggle("hide", v); };
    on("#edit", () => { show(true); ed.text.focus(); }); const key = `${id}:edit:${run.channel}`, before = [ed.subject?.value || "", ed.text.value];
    const back = keepForm(ed, key, before.join("\n"));
    $("#cancel").onclick = () => { kept.drop(key); if (ed.subject) ed.subject.value = before[0]; ed.text.value = before[1]; ed.vouched.checked = false; $("#live").innerHTML = ""; show(false); };
    let t; const values = () => ({ subject: ed.subject?.value || "", text: ed.text.value, vouched: ed.vouched.checked });
    ed.oninput = () => { clearTimeout(t); t = setTimeout(async () => { try { const { checks } = await post("check", values()); const bad = checks.filter((c) => !c.ok); $("#live").innerHTML = `<ul class="checks">${bad.map((c) => `<li class="no">${esc(c.label)}<span>${esc(c.problem)}</span></li>`).join("") || "<li>Every check still passes</li>"}</ul>`; } catch {} }, 350); };
    if (back && ((ed.subject?.value || "") !== before[0] || ed.text.value !== before[1])) { show(true); ed.oninput(); }
    ed.onsubmit = attempt(async () => { await post("edit", values()); kept.drop(key); await again(); toast("Changes saved."); });
  }
}

// Dashboard --------------------------------------------------------------------------------
const STATE = { queued: "Waiting to start", working: "Working", paused: "Paused", found: "Right person", question: "Needs your answer", ready: "Ready to review", approved: "Approved", rejected: "Turned down", held: "No message written", stopped: "Stopped", failed: "Failed" };
const WAITS = ["ready", "question", "found"];
let filter = kept.get("filter") || "all";
async function dashboard() {
  title("Dashboard"); current = "dashboard";
  const [s, runs, watch, tune] = await Promise.all([api("/api/stats"), api("/api/runs"), api("/api/watch"), api("/api/tuning")]);
  if (current !== "dashboard") return;
  if (!runs.length && !boot.me) {  // The first visit. Example runs are put in once, so there is something to look at.
    const made = await api("/api/runs/examples?first=1", "POST").catch(() => ({ started: 0 }));
    if (current !== "dashboard") return;
    if (made.started) return dashboard();
  }
  if (!runs.length) { main.innerHTML = `<h1>No runs yet</h1><p class="lede">Runs, results and what they cost in time show up here.</p><div class="row gap"><button class="btn main" id="fill">Add the example runs</button><a class="btn" href="/" data-go>Start with a prospect</a></div><p class="small quiet gap">${boot.me ? "Your runs are saved in your account." : "Your runs are saved and stay here when you come back in this browser. Sign in to see them on any device."}</p>`; $("#fill").onclick = attempt(async () => { await api("/api/runs/examples", "POST"); dashboard(); }); return; }
  const shipped = runs.filter((r) => r.shipped).length, id = s.identity, saved = s.seconds ? Math.max(0, Math.round(s.timed * (boot.byHand - s.seconds / 60))) : 0;
  const groups = { all: "All", todo: "Needs you", approved: "Approved", none: "No message", failed: "Failed" };
  const inGroup = (r) => filter === "all" || (filter === "todo" && WAITS.includes(r.status)) || (filter === "approved" && r.status === "approved") || (filter === "none" && ["held", "stopped", "rejected"].includes(r.status)) || (filter === "failed" && r.status === "failed");
  const most = Math.max(1, ...s.turned_down.map(([, n]) => n));
  main.innerHTML = `<div class="head"><div><h1>${s.waiting ? `${plural(s.waiting, "prospect")} ${s.waiting === 1 ? "needs" : "need"} you` : "Nothing is waiting for you"}</h1><p class="quiet">${plural(s.runs, "run")} on this desk, ${s.live} live.${shipped ? ` ${plural(shipped, "example run")} came with the app.` : ""}</p></div><div class="row"><a class="btn" href="/api/export.csv" download>Download approved messages</a></div></div>
  <div class="facts">
    <div><b>${s.seconds ? `${Math.round(s.seconds)} s` : "–"}</b>${s.seconds ? `typical time from name to draft in live runs. By hand it takes about ${boot.byHand} minutes, so that's about ${saved} minutes saved` : "typical time from name to draft. It counts live runs only, not the saved examples"}.</div>
    <div><b>${s.approved ? `${s.unedited} of ${s.approved}` : "–"}</b>approved messages went out without an edit</div>
    <div><b>${s.stopped} of ${s.done}</b>runs were stopped or questioned before a message was written</div>
    <div><b>${id.checked ? `${id.wrong} of ${id.checked}` : "–"}</b>${id.checked ? "confirmed people turned out wrong when you checked. It should be zero." : "confirmed people checked by hand so far. Open a run and say if it's the right person."}</div>
    <div><b>${s.replies.sent ? `${s.replies.answered} of ${s.replies.sent}` : "–"}</b>${s.replies.sent ? `sent messages got an answer, and ${s.replies.yes} ${s.replies.yes === 1 ? "was" : "were"} interested` : "answers so far. Open an approved message and say what came back"}.</div>
    <div><b>${s.used ? s.used.searches : "–"}</b>${s.used ? `web searches for a typical live prospect, with ${s.used.ai} AI answers${s.used.tokens ? ` and about ${Math.round(s.used.tokens / 1000)} thousand tokens` : ""}` : "web searches for a typical live prospect, counted from your own runs"}.</div>
  </div>
  ${tuning(tune)}
  ${watch.length ? `<section class="gap"><h2>People you're watching</h2><p class="small quiet">No good reason to write yet, or away. ${watch.some((w) => w.due) ? "The ones marked below are due for another look." : `The next one is due on ${day(watch[0].on)}.`} A look uses one live search, so it starts when you say so.</p><div class="scroll"><table class="table"><thead><tr><th>Prospect</th><th class="opt">Why not yet</th><th>Look again</th><th></th></tr></thead><tbody>${watch.map((w) => `<tr><td><a href="/runs/${w.id}" data-go><b>${esc(w.name)}</b></a><br><span class="small quiet">${esc([w.role, w.company].filter(Boolean).join(", "))}${w.mode === "saved" ? " (example)" : ""}</span></td><td class="opt">${esc(w.why)}</td><td>${w.due ? '<span class="state question">Due now</span>' : esc(day(w.on))}</td><td><button class="btn" data-look="${w.id}" aria-label="Look again for ${esc(w.name)}">Look again</button></td></tr>`).join("")}</tbody></table></div></section>` : ""}
  ${s.turned_down.length ? `<section class="gap"><h2>Why hooks were turned down</h2><p class="small quiet">${s.turned_down.reduce((a, [, n]) => a + n, 0)} of ${s.hooks} hooks never made it into a message</p><ul class="bars gap">${s.turned_down.map(([k, n]) => `<li><span>${esc(k)}</span><i data-w="${(n / most) * 100}"></i><span>${n}</span></li>`).join("")}</ul></section>` : ""}
  <section class="gap"><div class="head"><h2>Runs</h2><div class="tabs">${Object.entries(groups).map(([k, v]) => `<button aria-selected="${k === filter}" data-filter="${k}">${v}</button>`).join("")}</div></div>
  <div class="scroll"><table class="table"><thead><tr><th>Prospect</th><th>Status</th><th class="opt">What happened</th><th class="opt">Selling</th><th class="opt">Time</th><th class="opt">Started</th></tr></thead><tbody>${runs.filter(inGroup).map((r) => `<tr><td><a href="/runs/${r.id}" data-go><b>${esc(r.name)}</b></a><br><span class="small quiet">${esc([r.role, r.company].filter(Boolean).join(", "))}${r.mode === "saved" ? " (example)" : ""}</span></td><td><span class="state ${r.status}">${STATE[r.status]}</span></td><td class="opt">${esc(r.headline)}</td><td class="opt">${esc(r.seller)}</td><td class="opt nowrap">${r.seconds && !r.shipped ? `${r.seconds} s` : ""}</td><td class="opt nowrap">${r.shipped ? "Example" : esc(when(r.created))}</td></tr>`).join("") || '<tr><td colspan="6">Nothing in this group.</td></tr>'}</tbody></table></div></section>`;
  main.querySelectorAll("[data-w]").forEach((i) => { i.style.width = `${i.dataset.w}%`; });
  main.querySelectorAll("[data-filter]").forEach((b) => b.onclick = () => { filter = b.dataset.filter; kept.set("filter", filter); dashboard(); });
  const open = runs.filter((r) => ["queued", "working"].includes(r.status));
  if (open.length) timer = setTimeout(() => current === "dashboard" && dashboard(), 1500);
  main.insertAdjacentHTML("beforeend", `<p class="small quiet gap">${boot.me ? "These are your own runs. Managers and admins in your team can read them too." : "Your runs are saved and will be here when you come back in this browser. Nobody else can open them. To see them on another device, <a href=\"/team\" data-go>sign in</a>."} <button type="button" class="btn plain inline" id="forget">Delete all of it</button></p>`);
  $("#forget").onclick = attempt(async () => {
    if (!confirm(boot.me ? "Delete all your runs, lists and your style? The team's do-not-contact list and product stay. It can't be undone." : "Delete all runs, lists, your product, your style and the do-not-contact list from this browser's desk? It can't be undone.")) return;
    await api("/api/desk", "DELETE"); try { Object.keys(localStorage).filter((k) => k.startsWith("gw:")).forEach((k) => localStorage.removeItem(k)); } catch { /* Blocked. */ }
    boot = null; toast("Everything is deleted."); go("/");
  });
  const tell = (id, f) => { const el = $(id); if (el) el.onclick = attempt(f); };
  tell("#apply", async () => { if (confirm("Use these points for new runs? Runs you already have stay as they are.")) { Object.assign(boot, await api("/api/tuning/apply", "POST")); toast("New runs use these points."); await dashboard(); } });
  tell("#untune", async () => { Object.assign(boot, await api("/api/tuning/reset", "POST")); toast("The points are back where they started."); await dashboard(); });
  main.querySelectorAll("[data-look]").forEach((b) => b.onclick = attempt(async () => go(`/runs/${(await api(`/api/runs/${b.dataset.look}/look`, "POST", {})).id}`)));
}

// Points that follow replies. Shown first, used only when somebody agrees.
function tuning(t) {
  return `<section class="gap" id="tuning"><h2>Which reasons get answers</h2><p class="small quiet">${esc(t.say)} ${t.ready ? "Groups with few messages move less, and under 8 they don't move at all." : 'After you approve a message, say on its page what came back.'}</p>
  ${t.table.length ? `<div class="scroll gap-s"><table class="table"><thead><tr><th>Reason</th><th>Messages</th><th>Answered</th><th>Points now</th><th>${t.ready ? "Points that fit" : "Would change"}</th></tr></thead><tbody>${t.table.map((r, i) => `${!i || t.table[i - 1].g !== r.g ? `<tr><th colspan="5" scope="colgroup" class="small quiet">${esc(r.group)}</th></tr>` : ""}<tr><td>${esc(r.name)}</td><td>${r.sent}</td><td>${Math.round((r.answered / r.sent) * 100)}%</td><td>${r.now}</td><td>${t.ready ? `<b class="${r.new > r.now ? "up" : r.new < r.now ? "down" : ""}">${r.new}</b>` : "Not yet"}</td></tr>`).join("")}</tbody></table></div>` : ""}
  <div class="row gap-s">${t.ready ? (t.may ? '<button class="btn main" id="apply">Use these points</button>' : '<span class="small quiet">An admin can switch to these points.</span>') : ""}${t.tuned && t.may ? '<button class="btn" id="untune">Back to the first points</button>' : ""}</div></section>`;
}

// Bulk search ------------------------------------------------------------------------------
const FIELDS = [["name", "Name"], ["role", "Job title"], ["company", "Company"], ["website", "Website"]];
const nextWaiting = (runs, after) => { const i = runs.findIndex((r) => r.id === after); return [...runs.slice(i + 1), ...runs.slice(0, Math.max(i, 0))].find((r) => WAITS.includes(r.status) && r.id !== after); };

async function readFile(file, isSample) {
  if (file.size > 4e6) throw new Error("This file is too big. The most is 4 MB. Split it, or copy the names and paste them.");
  let r;
  try { r = await fetch("/api/bulk/file", { method: "POST", headers: { "Content-Type": "application/octet-stream", "X-Groundwork": "1", "X-File-Name": encodeURIComponent(file.name), ...(isSample ? { "X-Sample": "1" } : {}) }, body: file }); } catch { throw new Error("The file didn't arrive. Check your connection and try again."); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "This file can't be read. Copy the names and paste them.");
  return data;
}

async function many() {
  $("#who").innerHTML = '<p class="quiet">Opening your lists</p>';
  const { lists, sample } = await api("/api/bulk");
  if (!chosenMode("many")) return;
  $("#who").innerHTML = `<form id="paste" class="sheet stack"><label>Paste anything with names in it <span class="quiet">a list, cells from a sheet, an email, a sentence</span><textarea name="text" class="tall" spellcheck="false" placeholder="Jo Park, Marketing Director, Acme&#10;Sam Lee, Head of Support, Beta Foods; Mei Tan, CFO, Theta&#10;Please also write to Ravi Kumar, who runs HR at Zeta Labs"></textarea></label>
  <div class="row"><button class="btn main">Read the text</button><span class="quiet">or</span><label class="btn file">Choose a file<input type="file" accept=".pdf,.docx,.xlsx,.xlsm,.xls,.csv,.tsv,.txt"></label></div>
  <p class="small samples">Just looking? Try a sample: <button type="button" id="sample">text</button>, <button type="button" data-sample="pdf">PDF</button>, <button type="button" data-sample="docx">Word</button> or <button type="button" data-sample="xlsx">Excel</button>. They cost no live search.</p>
  <p class="small quiet">PDF, Word, Excel, CSV or text, up to 4 MB and ${boot.bulkMax} people. You can drop a file here too. Nothing is looked up until you've checked how it was read.</p></form>
  <section id="sheet" class="gap" aria-live="polite"></section>
  ${lists.length ? `<section class="gap"><h2>Earlier lists</h2><div class="scroll gap-s"><table class="table"><thead><tr><th>List</th><th>Progress</th><th class="opt">Needs you</th><th class="opt">Approved</th><th class="opt">Started</th></tr></thead><tbody>${lists.map((l) => `<tr><td><a href="/bulk/${l.id}" data-go><b>${esc(l.title)}</b></a></td><td>${l.total - l.open} of ${l.total} done</td><td class="opt">${l.waiting}</td><td class="opt">${l.approved}</td><td class="opt nowrap">${esc(when(l.at))}</td></tr>`).join("")}</tbody></table></div></section>` : ""}`;
  const f = $("#paste"), box = $("#sheet"), old = kept.get("bulk") || {}; let isSample = !!old.sample;
  f.text.value = old.text || "";
  const save = (more) => kept.set("bulk", { ...(kept.get("bulk") || {}), text: f.text.value, sample: isSample, ...more });
  const reading = async (what, name, job) => {
    box.innerHTML = `<p class="reading" role="status">Reading ${esc(what)}</p>`;
    try {
      const r = await job(), from = { name, what: r.kind ? `${what}, ${r.kind === "Text" || r.kind === "CSV" ? "a text file" : r.kind === "Excel" ? "an Excel file" : r.kind === "Word" ? "a Word file" : r.kind === "PDF" ? "a PDF" : "a table"}` : "your text", notes: r.notes || [], maybe: r.maybe || [], how: r.how };
      kept.drop("bulk:run"); save({ rows: r.rows, from });
      if (chosenMode("many")) bulkSheet(r, from);
    } catch (x) {
      kept.drop("bulk:run"); save({ rows: null, from: null });
      box.innerHTML = `<p class="problem" role="alert">${esc(x.message)}</p>`;
    }
  };
  f.text.oninput = () => { isSample = false; save(); };
  f.onsubmit = attempt(() => reading("your text", isSample ? "Sample list" : "", () => api("/api/bulk/check", "POST", { text: f.text.value, sample: isSample })));
  $("#sample").onclick = attempt(async () => { f.text.value = sample; isSample = true; await reading("the sample list", "Sample list", () => api("/api/bulk/check", "POST", { text: sample, sample: true })); });
  main.querySelectorAll("[data-sample]").forEach((x) => x.onclick = attempt(() => { const name = `prospects.${x.dataset.sample}`; isSample = true; return reading(name, "Sample list", async () => readFile(new File([await (await fetch(`/static/samples/${name}`)).blob()], name), true)); }));
  const take = attempt((file) => { isSample = false; return reading(file.name, file.name.replace(/\.\w+$/, "").slice(0, 80), () => readFile(file)); });
  $("input[type=file]", f).onchange = (e) => { const file = e.target.files[0]; e.target.value = ""; if (file) take(file); };
  f.ondragover = (e) => { e.preventDefault(); f.classList.add("over"); }; f.ondragleave = () => f.classList.remove("over");
  f.ondrop = (e) => { f.classList.remove("over"); const file = e.dataTransfer.files[0]; if (file) { e.preventDefault(); take(file); } };
  if (old.rows?.length) {  // The table comes back too. It's checked again, because things may have changed since.
    try { const r = await api("/api/bulk/check", "POST", { rows: old.rows.map(sendable) }); if (chosenMode("many")) bulkSheet({ ...r, rows: r.rows.map((x, i) => ({ ...x, on: old.rows[i].on })) }, old.from || {}, true); } catch (x) { toast(x.message); }
  }
}

const sendable = ({ line, name, role, company, website, note, linkedin, place, check, case: c }) => ({ line, name, role, company, website, note, linkedin: linkedin || "", place: place || "", check: check || "", case: c });
function bulkSheet(first, from, again) {
  let rows = first.rows, left = first.left, asked = 0;
  const live = () => rows.filter((r) => r.on && !r.case).length;
  const tick = () => { let room = left; rows.forEach((r) => { if (r.on === undefined || r.state === "bad") r.on = r.state === "ok" && (r.case || room > 0); if (r.on && !r.case) room--; }); };
  tick();
  const box = $("#sheet");
  box.innerHTML = `<div class="head"><div><h2>${plural(rows.length, "prospect")} found in ${esc(from.what || "your text")}</h2><p class="small quiet">${from.how === "ai" ? "The AI read the running text, and every name was found again in it, word for word. " : ""}Change anything that's in the wrong place. Only ticked lines are searched.</p></div></div>
  ${(from.notes || []).map((n) => `<p class="tip small">${esc(n)}</p>`).join("")}
  ${from.maybe?.length ? `<div class="tip small maybe"><b>These names are in the text too, but weren't read as prospects.</b> Add the ones you want.<ul>${from.maybe.map((m, i) => `<li><button type="button" class="btn plain" data-maybe="${i}">Add ${esc(m.name)}</button> <span class="quiet">${esc(m.line)}</span></li>`).join("")}</ul></div>` : ""}
  <div class="scroll"><table class="table rows"><thead><tr><th><input type="checkbox" id="all" aria-label="Tick every line"></th>${FIELDS.map(([, l]) => `<th>${l}</th>`).join("")}<th>What will happen</th></tr></thead><tbody>${rows.map((r, i) => `<tr data-i="${i}"><td><input type="checkbox" aria-label="Search line ${r.line}"></td>${FIELDS.map(([k, l]) => `<td data-l="${l}"><input data-k="${k}" value="${esc(r[k])}" aria-label="${l}, line ${r.line}"></td>`).join("")}<td class="say"></td></tr>`).join("")}</tbody></table></div><button type="button" class="btn plain" id="addline">Add a line</button>
  <form id="run" class="sheet stack gap"><div class="pair"><label>Name of this list<input name="title" maxlength="80" value="${esc(from.name || `List of ${new Date().toLocaleDateString(undefined, { day: "numeric", month: "long" })}`)}"></label>${channelPicker()}</div>
  <fieldset class="how-far"><legend>How far should it go?</legend><label class="tick"><input type="radio" name="far" value="all" checked><span>Research everyone and write a draft <span class="quiet">if there is a good reason</span></span></label><label class="tick"><input type="radio" name="far" value="person"><span>Only check that they're the right people <span class="quiet">so you can choose who gets a message</span></span></label></fieldset>
  <p id="count"></p><div class="row"><button class="btn main" id="begin"></button><button type="button" class="btn plain" id="over">Start over</button></div></form>`;
  keepForm($("#run"), "bulk:run");
  $("#over").onclick = () => { kept.drop("bulk"); kept.drop("bulk:run"); many(); $("#whom").scrollIntoView({ block: "start" }); };
  const more = async (row) => { const list = [...rows, { line: Math.max(0, ...rows.map((x) => x.line)) + 1, name: "", role: "", company: "", website: "", note: "", ...row }]; const back = await api("/api/bulk/check", "POST", { rows: list.map(sendable) }); bulkSheet({ ...back, rows: back.rows.map((x, i) => ({ ...x, on: rows[i]?.on })) }, from, true); remember(); $(`tr[data-i="${list.length - 1}"] [data-k=${row.name ? "company" : "name"}]`)?.focus(); };
  $("#addline").onclick = attempt(() => more({}));
  box.querySelectorAll("[data-maybe]").forEach((b) => b.onclick = attempt(async () => { const [m] = from.maybe.splice(b.dataset.maybe, 1); await more({ name: m.name }); }));
  const remember = () => kept.set("bulk", { ...(kept.get("bulk") || {}), rows, from });
  const paint = () => {
    remember();
    box.querySelectorAll("tr[data-i]").forEach((tr) => { const r = rows[tr.dataset.i], c = $("[type=checkbox]", tr); c.checked = !!r.on; c.disabled = r.state === "bad"; tr.className = r.on ? "" : "off"; const say = $(".say", tr); say.className = `say ${r.state}`; say.textContent = r.why || (r.case ? "Ready. Uses saved pages." : "Ready"); if (r.place) say.insertAdjacentHTML("beforeend", `<br><span class="small quiet">${esc(r.place)}</span>`); });
    const on = rows.filter((r) => r.on).length, n = live(), bad = rows.filter((r) => r.state === "bad").length, open = rows.filter((r) => r.state !== "bad").length, over = n > left;
    $("#all").checked = on > 0 && on === open; $("#all").indeterminate = on > 0 && on < open;
    $("#count").className = over ? "problem" : "small quiet";
    $("#count").textContent = over ? `That's ${n} live searches, and ${left} ${left === 1 ? "is" : "are"} left for today. Untick ${n - left}.` : `${n ? `Uses ${n} of the ${left} live searches left for today.` : on ? "Uses no live searches." : left ? "Tick at least one line." : "Today's live searches are used up. Come back tomorrow, or use the sample list."}${bad ? ` ${plural(bad, "line")} can't be searched yet.` : ""}`;
    $("#begin").textContent = on ? `Search ${plural(on, "prospect")}` : "Search"; $("#begin").disabled = !on || over;
  };
  paint();
  const send = () => rows.map(sendable);
  box.querySelectorAll("tr[data-i]").forEach((tr) => {
    const r = () => rows[tr.dataset.i];
    $("[type=checkbox]", tr).onchange = (e) => { r().on = e.target.checked; paint(); };
    tr.querySelectorAll("[data-k]").forEach((inp) => { inp.oninput = () => { r()[inp.dataset.k] = inp.value; remember(); }; });
    tr.querySelectorAll("[data-k]").forEach((inp) => inp.onchange = attempt(async () => {
      r()[inp.dataset.k] = inp.value; r().on = undefined; if (inp.dataset.k !== "role") r().check = ""; const mine = ++asked;
      const back = await api("/api/bulk/check", "POST", { rows: send() });
      if (mine !== asked) return;  // A newer change is on its way.
      const was = rows; left = back.left; rows = back.rows.map((x, i) => ({ ...x, on: was[i].on })); tick(); paint();
      tr.querySelectorAll("[data-k]").forEach((x) => { if (x !== document.activeElement) x.value = r()[x.dataset.k]; });
    }));
  });
  $("#all").onchange = (e) => { rows.forEach((r) => { r.on = e.target.checked && r.state !== "bad"; }); paint(); };
  $("#run").onsubmit = attempt(async (e) => {
    const f = e.target, keep = new Set(rows.flatMap((r, i) => (r.on ? [i] : [])));
    const made = await api("/api/bulk", "POST", { rows: send().filter((_, i) => keep.has(i)), channel: f.channel.value, title: f.title.value, only_person: f.far.value === "person", seller: selling() });
    if (made.skipped.length) toast(`${plural(made.skipped.length, "line")} left out: ${made.skipped[0].why}`);
    kept.drop("bulk"); kept.drop("bulk:run");
    go(`/bulk/${made.id}`);
  });
  if (!again) box.scrollIntoView({ block: "start" });
}

const GROUPS = { all: ["All"], todo: ["Needs you", ...WAITS], approved: ["Approved", "approved"], none: ["No message", "held", "stopped", "rejected"], open: ["Not finished", "queued", "working", "paused"], failed: ["Failed", "failed"] };
async function bulkList(id) {
  current = `bulk/${id}`; let last = "", show = kept.get(`show:${id}`) || "all";
  const post = async (what, say) => { const { changed } = await api(`/api/bulk/${id}/${what}`, "POST"); toast(say(changed)); pump(); last = ""; await tick(); };
  const tick = async () => {
    clearTimeout(timer);
    let b;
    try { b = await api(`/api/bulk/${id}`); } catch (x) { if (last) { timer = setTimeout(tick, 4000); return; } throw x; }
    if (current !== `bulk/${id}`) return;
    const now = JSON.stringify(b) + show;
    if (now !== last) { draw(b); last = now; }
    if (b.runs.some((r) => ["queued", "working"].includes(r.status))) timer = setTimeout(tick, 1800);
  };
  const draw = (b) => {
    title(b.title);
    const n = (...st) => b.runs.filter((r) => st.includes(r.status)).length, total = b.runs.length, open = n("queued", "working", "paused"), done = total - open, waits = n(...WAITS);
    const focus = document.activeElement?.dataset?.f;
    const parts = [["ready", n("ready", "approved", "found")], ["ask", n("question")], ["none", n("held", "stopped", "rejected")], ["fail", n("failed")]];
    main.innerHTML = `<p class="small"><a href="/bulk" data-go>All lists</a></p><div class="head"><div><h1>${esc(b.title)}</h1><p class="quiet" role="status">${open ? `${done} of ${total} done${n("working") ? `, working on ${n("working")}` : ""}${n("paused") ? `, ${n("paused")} paused` : ""}` : `All ${total} done`}</p></div>
    <div class="row">${waits ? `<button class="btn main" data-f="next">Review the next one</button>` : ""}${n("queued") ? '<button class="btn" data-f="pause">Pause the rest</button>' : ""}${n("paused") ? '<button class="btn" data-f="carry">Carry on</button>' : ""}${n("failed") ? `<button class="btn" data-f="retry">Try ${n("failed")} failed again</button>` : ""}${n("found") && !n("queued") ? `<button class="btn" data-f="write">Research and write to ${n("found") === 1 ? "the one" : `all ${n("found")}`} confirmed</button>` : ""}<a class="btn" href="/api/bulk/${id}/results.csv" download>Download results</a></div></div>
    <div class="progress" role="progressbar" aria-label="Progress" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${done}">${parts.map(([k, v]) => (v ? `<i class="${k}" data-w="${(v / total) * 100}"></i>` : "")).join("")}</div>
    ${open && boot.held ? `<p class="small quiet">${boot.later ? "You can close this tab. The server carries on by itself, and the results are here when you come back." : "Keep this tab open while it works. You can move to other pages of the app. If you close it, the list carries on when you come back."}</p>` : ""}
    <div class="facts"><div><b>${n("ready", "approved")}</b>${n("ready", "approved") === 1 ? "draft" : "drafts"} written, ${n("approved")} approved</div><div><b>${n("question")}</b>${n("question") === 1 ? "needs" : "need"} your answer first</div><div><b>${n("held", "stopped", "rejected")}</b>got no message, on purpose</div>${n("found") ? `<div><b>${n("found")}</b>confirmed, not researched yet</div>` : ""}${n("failed") ? `<div><b>${n("failed")}</b>failed and can be tried again</div>` : ""}</div>
    <div class="tabs">${Object.entries(GROUPS).filter(([k, [, ...st]]) => k === "all" || k === show || n(...st)).map(([k, [l, ...st]]) => `<button aria-selected="${k === show}" data-f="g-${k}" data-g="${k}">${l} ${k === "all" ? total : n(...st)}</button>`).join("")}</div>
    <div class="scroll"><table class="table"><thead><tr><th>Order</th><th>Prospect</th><th>Status</th><th class="opt">Why this place</th><th class="opt">What happened</th><th class="opt">Reason to write</th></tr></thead><tbody>${b.runs.filter((r) => show === "all" || GROUPS[show].includes(r.status)).map((r) => `<tr><td class="place">${r.rank || ""}</td><td><a href="/runs/${r.id}" data-go data-f="${r.id}"><b>${esc(r.name)}</b></a><br><span class="small quiet">${esc([r.role, r.company].filter(Boolean).join(", "))}${r.mode === "saved" ? " (example)" : ""}</span></td><td><span class="state ${r.status}">${STATE[r.status]}</span></td><td class="opt">${esc(r.rank_why)}</td><td class="opt">${esc(r.headline)}</td><td class="opt">${r.hook ? `${esc(r.hook.text)} <span class="quiet nowrap">${r.hook.points} points</span>` : ""}</td></tr>`).join("") || '<tr><td colspan="6">Nothing in this group.</td></tr>'}</tbody></table></div>`;
    main.querySelectorAll("[data-w]").forEach((i) => { i.style.width = `${i.dataset.w}%`; });
    main.querySelectorAll("[data-g]").forEach((x) => x.onclick = () => { show = x.dataset.g; kept.set(`show:${id}`, show); draw(b); });
    const on = (f, fn) => { const el = main.querySelector(`[data-f="${f}"]`); if (el) el.onclick = attempt(fn); };
    on("next", async () => go(`/runs/${nextWaiting(b.runs).id}`));
    on("pause", () => post("pause", (k) => `${plural(k, "prospect")} paused. The ones already running finish.`));
    on("carry", () => post("carry", (k) => `Carrying on with ${k}.`));
    on("retry", () => post("retry", (k) => `Trying ${k} again.`));
    on("write", () => post("write", (k) => `Looking for a reason to write to ${k}.`));
    if (focus) main.querySelector(`[data-f="${focus}"]`)?.focus({ preventScroll: true });
  };
  await tick();
}

// Do not contact ---------------------------------------------------------------------------
async function contacts() {
  title("Do not contact");
  const list = await api("/api/contacts");
  main.innerHTML = `<h1>People and companies to leave alone</h1><p class="lede">This list is checked first, before anything is looked up. ${boot.me ? "Your whole team shares it." : ""}</p>
  <div class="start gap"><form class="sheet stack" id="add"><h2>Add someone</h2><div class="pair"><label>Name <span class="quiet">or leave empty for the whole company</span><input name="name"></label><label>Company<input name="company"></label></div>
  <label>Why<select name="status">${Object.entries(boot.statuses).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("")}</select></label><div class="pair"><label>Looked after by <span class="quiet">optional</span><input name="owner"></label><label>Note <span class="quiet">optional</span><input name="note"></label></div><button class="btn main">Add to the list</button></form>
  <div>${list.length ? `<table class="table"><thead><tr><th>Who</th><th>Why</th><th></th></tr></thead><tbody>${list.map((c) => `<tr><td><b>${esc(c.name || "Everyone")}</b><br><span class="small quiet">${esc(c.company)}</span></td><td>${esc(boot.statuses[c.status])}${c.note ? `<br><span class="small quiet">${esc(c.note)}</span>` : ""}</td><td>${boot.me && boot.me.role !== "admin" ? "" : `<button class="btn plain" data-off="${c.id}" aria-label="Remove ${esc(c.name || c.company)}">Remove</button>`}</td></tr>`).join("")}</tbody></table>` : '<p class="quiet">The list is empty. When somebody asks you to stop, add them here, or use “They asked not to be contacted” when you turn a message down.</p>'}</div></div>`;
  const c = await api("/api/crm"), no = boot.me && boot.me.role !== "admin";
  if (location.pathname !== "/do-not-contact") return;
  main.insertAdjacentHTML("beforeend", `<section class="gap"><h2>From your CRM</h2><p class="lede">So nobody writes to a customer, an open deal or somebody who opted out.</p><div class="start two-up gap">
  <div class="sheet stack"><h3>Add a file</h3><p>Export your contacts from HubSpot, Salesforce, Zoho or any other CRM, as CSV or Excel. It needs a name or a company, and a stage, a status or an opt-out column.</p><p class="small quiet">Only the people and companies to skip are kept. A new file replaces the last one.${c.imported ? ` ${plural(c.imported, "line")} came from your last file.` : ""}</p>${no ? '<p class="small">Only an admin can add a file.</p>' : '<label class="btn file">Choose a file<input type="file" id="crmfile" accept=".csv,.tsv,.xlsx,.xls,.txt"></label>'}</div>
  <div class="sheet stack"><h3>Connect HubSpot</h3>${c.hubspot ? `<p><b>Connected.</b> Every live prospect is checked there first, and an approved message can be saved as a note.</p>${c.may ? '<button class="btn" id="unhook">Disconnect</button>' : ""}` : !c.team ? '<p>Every live prospect is checked there first, and an approved message can be saved as a note. This needs a team account, so nobody else can reach your CRM.</p><a class="btn" href="/team" data-go>Sign in or start a team</a>' : !c.may ? "<p>An admin can connect it.</p>" : !c.can ? "<p>This server needs APP_SECRET or a database before it can store a key.</p>" : `<form id="hook" class="stack"><label>Access token of a private app<input name="token" type="password" autocomplete="off" required minlength="20" maxlength="200" placeholder="pat-"></label><p class="small quiet">In HubSpot, make a private app that may read and write contacts and read companies. The token is stored encrypted and never shown again.</p><button class="btn">Connect</button></form>`}</div></div></section>`);
  const pickFile = $("#crmfile"), hook = $("#hook"), unhook = $("#unhook");
  if (pickFile) pickFile.onchange = attempt(async () => {
    const f = pickFile.files[0]; if (!f) return;
    if (f.size > 4e6) throw new Error("This file is too big. The most is 4 MB.");
    const got = await fetch("/api/crm/file", { method: "POST", headers: { "Content-Type": "application/octet-stream", "X-Groundwork": "1", "X-File-Name": encodeURIComponent(f.name) }, body: f }), d = await got.json().catch(() => ({}));
    pickFile.value = "";
    if (!got.ok) throw new Error(typeof d.detail === "string" ? d.detail : "This file can't be read.");
    await contacts(); toast(`Read ${plural(d.read, "line")}. ${d.by.customer} customers, ${d.by.in_talks} in talks, ${d.by.do_not_contact} opted out.`);
  });
  if (hook) hook.onsubmit = attempt(async () => { await api("/api/crm/hubspot", "PUT", { value: hook.token.value }); toast("HubSpot is connected."); await contacts(); });
  if (unhook) unhook.onclick = attempt(async () => { if (confirm("Disconnect HubSpot? Prospects are then no longer checked there.")) { await api("/api/crm/hubspot", "DELETE"); await contacts(); } });
  keepForm($("#add"), "contact");
  $("#add").onsubmit = attempt(async (e) => { await api("/api/contacts", "POST", Object.fromEntries(new FormData(e.target))); kept.drop("contact"); toast("Added to the list."); await contacts(); });
  main.querySelectorAll("[data-off]").forEach((b) => b.onclick = attempt(async () => { await api(`/api/contacts/${b.dataset.off}`, "DELETE"); await contacts(); }));
}

// Team -------------------------------------------------------------------------------------
function account() {
  const a = $("#account"); if (!a) return;
  a.textContent = boot.me ? boot.me.name.split(" ")[0] : "Sign in"; a.title = boot.me ? `${boot.me.team}, ${boot.me.role}` : "";
  if (location.pathname === "/team") a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
}
const ROLE_SAYS = { rep: "Researches and writes. Asks for approval.", manager: "Also reads everybody's runs, and approves.", admin: "Also owns the members, the product, the CRM and the do-not-contact list." };
const entered = async () => { boot = null; kept.drop("seller"); go("/team"); };
const word = (now) => `<label>Password${now ? "" : ' <span class="quiet">at least 10 characters</span>'}<input name="password" type="password" required ${now ? "" : 'minlength="10"'} maxlength="200" autocomplete="${now ? "current" : "new"}-password"></label>`;
async function teamPage() {
  title("Team");
  if (!boot.me) {
    main.innerHTML = `<h1>Work on this as a team</h1><p class="lede">You don't need an account to use Groundwork. Without one, everything stays in this browser. With a team, everybody shares one do-not-contact list and one product, and a manager approves messages before they go out.</p>
    <div class="start two-up gap"><form class="sheet stack" id="signin"><h2>Sign in</h2><label>Email<input name="email" type="email" required maxlength="120" autocomplete="username"></label>${word(true)}<button class="btn main">Sign in</button><p class="small quiet">Forgot your password? An admin of your team can make you a link for a new one.</p></form>
    <form class="sheet stack" id="startteam"><h2>Start a team</h2><label>Team or company<input name="team" required maxlength="60" autocomplete="organization"></label><div class="pair"><label>Your name<input name="name" required maxlength="60" autocomplete="name"></label><label>Email<input name="email" type="email" required maxlength="120" autocomplete="username"></label></div>${word(false)}<button class="btn">Start the team</button><p class="small quiet">You become its admin, and your runs in this browser come along. Use a password you use nowhere else. No mail is sent, so note it down.</p></form></div>`;
    $("#signin").onsubmit = attempt(async (e) => { await api("/api/team/signin", "POST", Object.fromEntries(new FormData(e.target))); await entered(); });
    $("#startteam").onsubmit = attempt(async (e) => { await api("/api/team/start", "POST", Object.fromEntries(new FormData(e.target))); await entered(); toast("Your team is ready. Invite the others below."); });
    return;
  }
  const t = await api("/api/team"), admin = t.me.role === "admin", lead = admin || t.me.role === "manager";
  if (location.pathname !== "/team") return;
  main.innerHTML = `<div class="head"><div><h1>${esc(t.name)}</h1><p class="quiet">You're signed in as ${esc(t.me.name)}, ${esc(t.roles[t.me.role].toLowerCase())}. ${esc(ROLE_SAYS[t.me.role])}</p></div><button class="btn" id="signout">Sign out</button></div>
  ${lead ? `<section class="gap"><h2>Waiting for your approval</h2>${t.asked.length ? `<div class="scroll gap-s"><table class="table"><thead><tr><th>Prospect</th><th>Written by</th><th class="opt">Reason to write</th><th>Asked</th><th></th></tr></thead><tbody>${t.asked.map((r) => `<tr><td><b>${esc(r.name)}</b><br><span class="small quiet">${esc([r.role, r.company].filter(Boolean).join(", "))}</span></td><td>${esc(r.by)}</td><td class="opt">${esc(r.hook?.text || "")}</td><td>${esc(when(r.at))}</td><td><a class="btn" href="/runs/${r.id}" data-go>Review</a></td></tr>`).join("")}</tbody></table></div>` : '<p class="quiet gap-s">Nothing is waiting.</p>'}</section>` : ""}
  <section class="gap"><h2>Members</h2><div class="scroll gap-s"><table class="table"><thead><tr><th>Name</th><th>Role</th>${lead ? '<th class="opt">Runs</th><th class="opt">Approved</th><th class="opt">Results noted</th>' : ""}${admin ? "<th></th>" : ""}</tr></thead><tbody>${t.members.map((m, i) => { const n = t.runs[i]; return `<tr><td><b>${esc(m.name)}</b><br><span class="small quiet">${esc(m.email)}</span></td><td>${admin ? `<select data-role="${m.id}" aria-label="Role of ${esc(m.name)}">${Object.entries(t.roles).map(([k, v]) => `<option value="${k}"${k === m.role ? " selected" : ""}>${esc(v)}</option>`).join("")}</select>` : esc(t.roles[m.role])}</td>${lead ? `<td class="opt">${n?.runs ?? ""}</td><td class="opt">${n?.approved ?? ""}</td><td class="opt">${n?.answers ?? ""}</td>` : ""}${admin ? `<td>${m.id === t.me.id ? "" : `<button class="btn plain" data-reset="${m.id}" aria-label="New password link for ${esc(m.name)}">New password</button> <button class="btn plain" data-out="${m.id}" aria-label="Remove ${esc(m.name)}">Remove</button>`}</td>` : ""}</tr>`; }).join("")}</tbody></table></div></section>
  ${admin ? `<div class="start two-up gap"><form class="sheet stack" id="invite"><h2>Invite somebody</h2><label>Role<select name="role">${Object.entries(t.roles).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("")}</select></label><p class="small quiet" id="rolesays">${esc(ROLE_SAYS.rep)}</p><button class="btn">Make a link</button></form>
  <div class="sheet stack"><h2>Approvals</h2><label class="tick"><input type="checkbox" id="gate" ${t.approvals ? "checked" : ""}><span>A manager or admin approves what reps write</span></label><p class="small quiet">If this is off, reps approve their own messages.</p></div></div><div id="madelink" aria-live="polite"></div>` : ""}
  ${lead ? `<details class="sheet gap"><summary>Who did what</summary><ul class="log">${t.events.map((e) => `<li><b>${esc(e.who)}</b> ${esc(e.what)}, ${esc(when(e.at))}</li>`).join("")}</ul></details>` : ""}
  <div class="row gap"><button class="btn plain" id="leave">Leave the team</button>${admin ? '<button class="btn plain" id="closeteam">Delete the team</button>' : ""}</div>
  <form id="closeform" class="sheet stack hide"><h2>Delete the team and everything in it?</h2><p>All members, runs and lists are gone for good. Type your password to go on.</p>${word(true)}<button class="btn">Delete everything</button></form>`;
  const on = (q, f) => { const el = $(q); if (el) el.onclick = attempt(f); };
  const made = (path, what) => { $("#madelink").innerHTML = `<div class="tip gap"><b>${esc(what)}</b> It works once, for 7 days. Send it to them yourself.<div class="row gap-s"><input readonly value="${esc(location.origin + path)}" aria-label="Link"><button type="button" class="btn" id="copylink">Copy link</button></div></div>`; on("#copylink", async () => { await toClipboard(location.origin + path); toast("Link copied."); }); $("#madelink").scrollIntoView({ block: "center" }); };
  on("#signout", async () => { await api("/api/team/signout", "POST"); await entered(); toast("You're signed out."); });
  on("#leave", async () => { if (confirm("Leave this team? Your runs stay with the team.")) { await api(`/api/team/member/${t.me.id}`, "DELETE"); await entered(); } });
  on("#closeteam", () => { $("#closeform").classList.toggle("hide"); });
  $("#closeform").onsubmit = attempt(async (e) => { await api("/api/team/close", "POST", { password: e.target.password.value }); await entered(); toast("The team is deleted."); });
  const inv = $("#invite"); if (inv) { inv.role.onchange = () => { $("#rolesays").textContent = ROLE_SAYS[inv.role.value]; }; inv.onsubmit = attempt(async () => made((await api("/api/team/invite", "POST", { role: inv.role.value })).path, `A link for a new ${t.roles[inv.role.value].toLowerCase()}.`)); }
  const gate = $("#gate"); if (gate) gate.onchange = attempt(async () => { await api("/api/team/settings", "PUT", { value: gate.checked ? "on" : "off" }); toast(gate.checked ? "Managers approve first." : "Reps approve their own messages."); });
  main.querySelectorAll("[data-role]").forEach((x) => x.onchange = attempt(async () => { try { await api(`/api/team/member/${x.dataset.role}`, "PUT", { role: x.value }); toast("Role changed."); } finally { boot = await api("/api/boot"); await teamPage(); } }));
  main.querySelectorAll("[data-reset]").forEach((x) => x.onclick = attempt(async () => made((await api(`/api/team/member/${x.dataset.reset}/reset`, "POST")).path, "A link to set a new password.")));
  main.querySelectorAll("[data-out]").forEach((x) => x.onclick = attempt(async () => { if (confirm("Remove this person? Their runs go to you.")) { await api(`/api/team/member/${x.dataset.out}`, "DELETE"); await teamPage(); } }));
}
async function joinPage(code) {
  title("Join a team");
  const i = await api(`/api/team/invite/${encodeURIComponent(code)}`);
  main.innerHTML = `<form class="sheet stack narrow" id="join"><h1>${i.reset ? "Set a new password" : `Join ${esc(i.team)}`}</h1><p>${i.reset ? `For your account in ${esc(i.team)}. You're signed out everywhere else.` : `${esc(i.by)} invited you as ${esc(i.role.toLowerCase())}.`}</p>${i.reset ? "" : '<label>Your name<input name="name" required maxlength="60" autocomplete="name"></label><label>Email<input name="email" type="email" required maxlength="120" autocomplete="username"></label>'}${word(false)}<button class="btn main">${i.reset ? "Save the password" : "Join"}</button></form>`;
  $("#join").onsubmit = attempt(async (e) => { await api("/api/team/join", "POST", { code, ...Object.fromEntries(new FormData(e.target)) }); await entered(); toast("You're in."); });
}

// What you sell ----------------------------------------------------------------------------
function sellerPage(draft) {
  title("What you sell");
  const locked = boot.me && boot.me.role !== "admin";
  if (draft) kept.set("seller", draft);
  draft ||= kept.get("seller");
  const s = draft || boot.seller || { company: "", sender: "", one_line: "", problems: [{ id: "p1", name: "", signals: [], functions: [] }], proofs: [], never_say: [], weights: boot.weights }, w = s.weights;
  const problem = (p, i) => `<div class="block" data-problem><input type="hidden" name="id" value="${esc(p.id)}"><label>Problem ${i + 1}, in the buyer's words<input name="name" value="${esc(p.name)}"></label><label>Signs of it <span class="quiet">phrases people use, separated by commas</span><textarea name="signals" rows="2">${esc(p.signals.join(", "))}</textarea></label><div class="fns">${Object.entries(boot.functions).map(([k, v]) => `<label class="tick"><input type="checkbox" name="fn" value="${k}" ${p.functions.includes(k) ? "checked" : ""}><span>${esc(v)}</span></label>`).join("")}</div></div>`;
  const num = (g, k, l) => `<label>${l}<input type="number" min="0" max="60" data-g="${g}" data-k="${k}" value="${w[g][k]}"></label>`;
  main.innerHTML = `<h1>What you sell</h1><p class="lede">Every reason to write is judged against this. ${boot.pick === "own" ? "New runs use the product below." : boot.pick === "none" ? "You've skipped it for now, so new runs mention no product." : `New runs sell ${esc(sellerCalled(boot.pick))}, a made-up product.`} ${boot.pick === "own" ? "" : "Describe yours here, and saving it switches to it."} You can switch at any time on <a href="/" data-go>Find prospects</a>.</p>
  <p id="unsaved" class="tip gap row${draft ? "" : " hide"}"><span>You have changes that aren't saved yet. New runs use them once you press Save.</span><button type="button" class="btn plain" id="discard">Throw them away</button></p>
  ${locked ? "" : `<p class="row gap"><button type="button" class="btn" id="example">Fill in a sample company</button><span class="small quiet">Replydesk, made up. Change what you like. Nothing is saved until you press Save.</span></p>`}
  <form id="read" class="sheet stack gap"><label>Describe your product and who buys it <span class="quiet">and let the AI fill in the rest for you to check</span><textarea name="text" placeholder="What it does, who it's for, and what they struggle with before they have it"></textarea></label><button class="btn" ${boot.keys.ai ? "" : "disabled"}>Fill in the form</button>${boot.keys.ai ? "" : '<p class="small quiet">Needs an AI key on this server. You can fill in the form by hand.</p>'}</form>
  <form id="seller" class="settings"><fieldset><legend>The basics</legend><div class="stack"><div class="pair"><label>Product or company<input name="company" value="${esc(s.company)}" required></label><label>Who signs<input name="sender" value="${esc(s.sender)}" required></label></div><label>What it does, in one sentence <span class="quiet">The message uses this almost word for word</span><input name="one_line" value="${esc(s.one_line)}" required></label>
  <label>Under your name in emails <span class="quiet">optional, up to four lines: job title, phone, postal address. Sales emails to the US must show a postal address</span><textarea name="signature" rows="2">${esc(s.signature || "")}</textarea></label>
  <label>Results you can prove <span class="quiet">one per line. Leave empty rather than guess</span><textarea name="proofs" rows="2">${esc(s.proofs.join("\n"))}</textarea></label><label>Phrases never to use <span class="quiet">one per line, on top of the built-in list</span><textarea name="never_say" rows="2">${esc(s.never_say.join("\n"))}</textarea></label><label>Rival products <span class="quiet">one per line. The app asks before writing to one of them, and never names them in a message</span><textarea name="rivals" rows="2">${esc((s.rivals || []).join("\n"))}</textarea></label></div></fieldset>
  <fieldset><legend>Problems you solve</legend><div id="problems">${s.problems.map(problem).join("")}</div><button type="button" class="btn" id="more">Add a problem</button></fieldset>
  <fieldset><legend>How hooks are scored</legend><p class="lede">These are judgements, not measurements. Tune them when you know which messages get replies.</p><div class="weights gap">${num("relevance", "direct", "About their own job")}${num("relevance", "adjacent", "Touches their job")}${num("fit", "names_it", "Names a problem you solve")}${num("fit", "makes_it_likely", "Makes it likely")}${num("closeness", "own_words", "Their own words")}${num("closeness", "they_discussed", "They spoke about it")}${num("closeness", "their_action", "They did it")}${num("closeness", "their_team", "Their team")}${num("closeness", "their_company", "Their company")}${num("freshness", "30", "Up to 30 days old")}${num("freshness", "90", "Up to 90 days old")}${num("freshness", "180", "Up to 180 days old")}${num("freshness", "365", "Older")}<label>Least points to write at all<input type="number" min="1" max="100" id="enough" value="${w.enough}"></label></div></fieldset>
  <div class="row gap"><button class="btn main">Save</button>${boot.seller ? '<button type="button" class="btn plain" id="reset">Delete mine</button>' : ""}</div></form>`;
  main.insertAdjacentHTML("beforeend", `<section class="settings gap"><form id="style"><fieldset><legend>How you write</legend><p class="lede">Paste up to five messages you've written yourself, with an empty line between them. New drafts take over your tone. They take no facts from these, and every check still counts.</p><label>Your messages<textarea name="text" rows="7">${esc(boot.style.join("\n\n"))}</textarea></label><div class="row gap"><button class="btn">Save my style</button></div></fieldset></form>
  <fieldset><legend>What it learned from drafts you turned down</legend>${boot.learned.length ? `<ul class="log">${boot.learned.map((x, i) => `<li>${esc(x.text)} <button type="button" class="btn plain" data-forget="${i}" aria-label="Forget: ${esc(x.text)}">Forget</button></li>`).join("")}</ul>` : '<p class="quiet">Nothing yet. When you turn a draft down and say why, later drafts avoid it.</p>'}</fieldset></section>`);
  if (locked) { $("#seller").querySelectorAll("input, textarea, button").forEach((x) => { x.disabled = true; }); $("#read").classList.add("hide"); $("#seller").insertAdjacentHTML("afterbegin", '<p class="tip gap">Only an admin can change what the team sells. How you write, further down, is your own.</p>'); }
  keepForm($("#style"), "style", boot.style.join("\n\n"));
  $("#style").onsubmit = attempt(async (e) => { const all = e.target.text.value.split(/\n\s*\n/).map((x) => x.trim()).filter(Boolean); Object.assign(boot, await api("/api/style", "PUT", { style: all.slice(0, 8) })); kept.drop("style"); toast(boot.style.length ? `Saved ${plural(boot.style.length, "message")}.${boot.style.length < all.length ? " Messages under eight words were left out, and five is the most." : ""}` : "Your style is empty now."); sellerPage(); });
  main.querySelectorAll("[data-forget]").forEach((b) => b.onclick = attempt(async () => { Object.assign(boot, await api("/api/style", "PUT", { forget: Number(b.dataset.forget) })); sellerPage(); }));
  const f = $("#seller"), lines = (v) => v.split("\n").map((x) => x.trim()).filter(Boolean);
  $("#more").onclick = () => { const n = main.querySelectorAll("[data-problem]").length; if (n < 8) $("#problems").insertAdjacentHTML("beforeend", problem({ id: `p${n + 1}`, name: "", signals: [], functions: [] }, n)); };
  $("#read").onsubmit = attempt(async (e) => { const r = await api("/api/seller/read", "POST", { text: e.target.text.value }); kept.drop("describe"); sellerPage(r); toast("Filled in. Check it, then save."); });
  keepForm($("#read"), "describe");
  if ($("#example")) $("#example").onclick = attempt(async () => {
    if (($("#unsaved").classList.contains("hide") ? boot.seller : true) && !confirm("Fill the form with a sample company? It replaces what's in the form now. What you saved earlier stays until you press Save.")) return;
    sellerPage(await api("/api/seller/example")); toast("Filled in with a made-up company. Press Save to use it.");
  });
  $("#discard").onclick = () => { kept.drop("seller"); sellerPage(); };
  const written = () => {
    const weights = structuredClone(w); main.querySelectorAll("[data-g]").forEach((i) => { weights[i.dataset.g][i.dataset.k] = Number(i.value); }); weights.enough = Number($("#enough").value);
    const problems = [...main.querySelectorAll("[data-problem]")].map((b) => ({ id: $("[name=id]", b).value, name: $("[name=name]", b).value, signals: $("[name=signals]", b).value.split(","), functions: [...b.querySelectorAll("[name=fn]:checked")].map((x) => x.value) }));
    return { company: f.company.value, sender: f.sender.value, signature: f.signature.value, one_line: f.one_line.value, proofs: lines(f.proofs.value), never_say: lines(f.never_say.value), rivals: lines(f.rivals.value), problems, weights };
  };
  const hold = () => { kept.set("seller", { ...s, ...written() }); $("#unsaved").classList.remove("hide"); };
  f.addEventListener("input", hold); f.addEventListener("change", hold);
  f.onsubmit = attempt(async () => { await api("/api/seller", "PUT", written()); Object.assign(boot, await api("/api/boot")); kept.drop("seller"); describe(false); sellerPage(); scrollTo(0, 0); toast("Saved. New runs use it."); });
  if ($("#reset")) $("#reset").onclick = attempt(async () => { if (!confirm("Delete the product you described? It can't be brought back.")) return; await api("/api/seller", "PUT", { reset: true }); Object.assign(boot, await api("/api/boot")); kept.drop("seller"); sellerPage(); toast("Deleted. New runs sell Loopback, the sample."); });
}

// How it works -----------------------------------------------------------------------------
async function accuracy() {
  title("Accuracy");
  const m = await api("/api/marks");
  main.innerHTML = `<h1>How often are the rules right?</h1><p class="lede">${m.of} lines were marked by hand. Opening this page runs every one of them through the same code a real run uses.</p>
  <div class="facts"><div><b>${m.first.right} of ${m.first.of}</b>right the first time, before any rule was changed for these lines. New text will do about this well, not better</div><div><b>${m.right} of ${m.of}</b>right now, after the rules were fixed for what they missed</div></div>
  <p class="tip gap"><b>What this doesn't tell you.</b> We wrote the lines ourselves, so they aren't a random sample. It measures the rules, not the AI that reads pages and writes. Bad news was the weakest, which is why the AI marks it too, and one of the two is enough to stop a hook.</p>
  <div class="scroll gap"><table class="table"><thead><tr><th>What it has to do</th><th>First try</th><th>Now</th></tr></thead><tbody>${m.groups.map((g) => `<tr><td><b>${esc(g.title)}</b><br><span class="small quiet">${esc(g.text)}</span>${g.missed.map((x) => `<br><span class="small why-not">Still wrong: “${esc(x.line)}”. It's ${esc(x.want)}.</span>`).join("")}</td><td class="nowrap">${g.first.right} of ${g.first.of}</td><td class="nowrap">${g.right} of ${g.of}</td></tr>`).join("")}</tbody></table></div>
  <p class="gap">On your own runs you can count it yourself. Open a run, say if it's the right person, and the <a href="/dashboard" data-go>Dashboard</a> keeps score.</p>`;
}

// A short tour for somebody who opens this for the first time. It walks through a real run.
const TOUR = [
  ["/", "#step1", "Start with what you sell", "It decides which news counts as a reason to write. You can skip it."],
  ["/", "#who", "Then say who", "Type one person, or paste a list. On the right are situations with saved pages. The next step opens the one where the biggest news is bad news."],
  ["run", ".steps", "Seven steps, and each can stop it", "The AI reads and writes. Plain code decides. You can read what every step did."],
  ["run", "#proof", "Nothing without a source", "The highlighted line in the message rests on these exact words, found on that page."],
  ["run", ".hooks", "What it turned down, and why", "The job cuts were the biggest news. They're never a reason to write."],
  ["/dashboard", ".facts", "Every run ends up here", "What's waiting for you, what was stopped, which reasons get answers, and who to look at again."],
];
async function tour(step) {
  if (step !== undefined) kept.set("tour", step);
  const at = kept.get("tour"); $("#tour")?.remove();
  if (at === null || at === undefined || !TOUR[at]) return;
  const [where, what, head, text] = TOUR[at];
  const here = where === "run" ? kept.get("tourrun") === location.pathname : location.pathname === where;
  if (!here) { if (step === undefined) { kept.drop("tour"); return; } }
  const box = document.createElement("aside"); box.id = "tour"; box.setAttribute("aria-live", "polite");
  box.innerHTML = `<p class="small">${at + 1} of ${TOUR.length}</p><h2>${esc(head)}</h2><p>${esc(text)}</p><div class="row gap"><button class="btn main" id="tnext">${at === TOUR.length - 1 ? "Done" : "Next"}</button>${at === TOUR.length - 1 ? "" : '<button class="btn plain" id="tstop">End the tour</button>'}</div>`;
  document.body.append(box);
  const show = (n = 0) => { const el = main.querySelector(what); document.querySelectorAll(".spot").forEach((x) => x.classList.remove("spot")); if (kept.get("tour") !== at) return; if (el) { el.classList.add("spot"); if (at) el.scrollIntoView({ block: "center" }); } else if (n < 60) setTimeout(() => show(n + 1), 500); };
  show();
  const end = () => { kept.drop("tour"); document.querySelectorAll(".spot").forEach((x) => x.classList.remove("spot")); box.remove(); };
  if ($("#tstop")) $("#tstop").onclick = end;
  $("#tnext").onclick = attempt(async () => {
    const next = TOUR[at + 1]; if (!next) return end();
    if (next[0] === where) return tour(at + 1);
    let path = next[0];
    if (path === "run") { path = `/runs/${(await api("/api/runs", "POST", { case: "bad_news" })).id}`; kept.set("tourrun", path); }
    kept.set("tour", at + 1); go(path);
  });
}

function how() {
  title("How it works");
  main.innerHTML = `<div class="how"><h1>It never writes to the wrong person, or for the wrong reason</h1><p class="lede">That's the aim, and every step below exists to serve it. AI reads and writes. Plain code decides, so the same evidence always gives the same answer.</p>
  <ol class="gap">${[
    ["What are you selling?", "You", "It decides which news counts as a reason to write. Choose a made-up seller to try the app, describe your own, or skip it. Each run keeps the seller it started with."],
    ["Who are you writing to?", "Code, AI for running text", "One person, a pasted text, or a PDF, Word or Excel file. Tables are read by code, column by column. The AI reads running text, and code finds every name in it again, so nobody is made up. You check the list before anything is looked up."],
    ["May we write?", "Code", "Checks opt-outs, customers and colleagues' deals before anything is looked up."],
    ["Right person?", "AI reads, code decides", "Starts from the company's website, not from the name. It reads the team page the way a visitor sees it, because former leaders often stay in the page's code. Then an independent source has to agree. Copies of one press release count as one source. If that fails, you decide."],
    ["What's new?", "AI reads", "Looks at interviews, podcasts, talks, video, public posts on X, Instagram and Facebook, news, filings and the company's job board. The job board matters most for people who never gave an interview."],
    ["Is it true?", "Code", "Compares each quote with the page, word for word. Drops anything undated, too old, about a namesake, or from an earlier job."],
    ["Which hook?", "Code", "Gives points for four things: does it matter to their job, does it lead to what you sell, how personal is it, how fresh is it. Bad news is never a reason to write. If nothing is good enough, nothing gets written."],
    ["The message", "AI writes, code checks", "One hook, one channel. Code checks every name and number. Then a second AI reads it as the person who would get it. One rewrite if something is wrong."],
    ["Your call", "You", "Edit, ask for a change, approve or turn it down. The app never sends anything."]].map(([a, b, c]) => `<li><b>${a}</b><span class="badge">${b}</span><p>${c}</p></li>`).join("")}</ol>
  <h2 class="gap">What it assumes</h2><ul>${["A prospect is a named person at a company. If you only know the company, it suggests who to pick.", "LinkedIn is searched for every live prospect, but only through the search engine. The app never opens LinkedIn or signs in, because its terms forbid automated reading. So it sees public profiles and posts, not everything.", "X, Instagram and Facebook are searched the same way. On Instagram and Facebook it reads the company's posts and posts about somebody's work, never the person's own account.", "It looks only at working life. Health, family, religion and private accounts are never a reason to write, and private reasons for leaving a job aren't repeated.", "A business challenge is fair to mention. Job cuts, lawsuits and accidents are not.", "The points are a judgement. They can be changed under “What you sell”."].map((x) => `<li>${x}</li>`).join("")}</ul>
  <h2 class="gap">What it can't do</h2><ul>${["Read pages behind a login or a paywall, or listen to a podcast. For podcasts it uses the published description.", "Find much about people in small private companies. Then it asks you, or writes nothing.", "Find email addresses. It leaves that to you."].map((x) => `<li>${x}</li>`).join("")}</ul></div>`;
}

route();

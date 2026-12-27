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
  document.querySelectorAll(".top nav a").forEach((a) => a.getAttribute("href") === path ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  try {
    boot ||= await api("/api/boot");
    const run = path.match(/^\/runs\/(\w+)$/);
    if (run) await runPage(run[1]);
    else if (path === "/dashboard") await dashboard();
    else if (path === "/do-not-contact") await contacts();
    else if (path === "/what-you-sell") sellerPage();
    else if (path === "/how-it-works") how();
    else home();
  } catch (x) { main.innerHTML = `<div class="sheet stack"><h1>This page can't be shown</h1><p>${esc(x.message)}</p><a class="btn" href="/" data-go>Start a new prospect</a></div>`; }
  scrollTo(0, 0);
}

// Start ------------------------------------------------------------------------------------
function channelPicker(value = "auto") {
  return `<label>Kind of message<select name="channel"><option value="auto">Let the app suggest one</option>${Object.entries(boot.channels).filter(([k]) => k !== "followup").map(([k, v]) => `<option value="${k}"${k === value ? " selected" : ""}>${esc(v)}</option>`).join("")}</select></label>`;
}
function home() {
  title("");
  const pre = JSON.parse(sessionStorage.getItem("prefill") || "{}"); sessionStorage.removeItem("prefill");
  const { ai, search } = boot.keys;
  main.innerHTML = `<div class="start">
  <section>
    <h1>Who are you writing to?</h1>
    <p class="lede">Groundwork checks that it's the right person, looks for one proven reason to write, and drafts a message around it. If there is no good reason, it says so.</p>
    ${ai && search ? "" : `<p class="tip gap small">${!ai && !search ? "No AI or search key is set on this server, so live research is limited and no message can be written for people you type in." : !ai ? "No AI key is set on this server, so no message can be written for people you type in." : "No search key is set on this server, so live research covers podcasts, job boards and the company's own site only."} ${boot.hosted ? "To fix it, add the missing key in Vercel, under Settings, Environment Variables, and deploy again." : "To fix it, press Ctrl + C in Terminal, then run <b>bash start.sh keys</b>."} The examples work fully.</p>`}
    <form id="one" class="stack">
      <div class="pair"><label>Name <span class="quiet">or leave empty to see who fits</span><input name="name" autocomplete="off" value="${esc(pre.name)}" placeholder="First and last name"></label>
      <label>Job title <span class="quiet">as on your list</span><input name="role" autocomplete="off" value="${esc(pre.role)}"></label></div>
      <div class="pair"><label>Company <span class="quiet">if you know it</span><input name="company" autocomplete="off" value="${esc(pre.company)}"></label>
      <label>Company website <span class="quiet">optional</span><input name="website" autocomplete="off" value="${esc(pre.website)}" placeholder="company.com" inputmode="url"></label></div>
      <details><summary>Add something only you can see</summary><label><span class="quiet">A LinkedIn post, a line from a call or an event. It goes through the same checks as everything else.</span><textarea name="note">${esc(pre.note)}</textarea></label></details>
      <p class="small quiet">Without a website, the app lists everyone it finds with that name, and you choose.</p>
      ${channelPicker()}
      <button class="btn main">Start research</button>
    </form>
    <details class="gap" id="many"><summary>Run a whole list</summary>
      <form class="stack"><label>Paste a CSV <span class="quiet">with the columns name, role, company, website, note. First and last name can be separate columns, and an email can stand in for the website. Up to ${boot.csvMax} at once.</span><textarea name="text" spellcheck="false" placeholder="name,role,company,website"></textarea></label>
      <label>Or choose a file<br><input type="file" accept=".csv,text/csv"></label>${channelPicker()}<button class="btn">Run the list</button></form></details>
  </section>
  <section aria-labelledby="ex">
    <h2 id="ex">Try a situation</h2>
    <p class="small quiet">Pages are saved, so these always work. The checks run for real.</p>
    <div class="gap">${boot.cases.map((c) => `<button class="example" data-case="${c.id}"><span class="what">${esc(c.situation)}</span><span class="who">${esc([c.prospect.name, c.prospect.role, c.prospect.company].filter(Boolean).join(", "))}${c.made_up ? ' <span class="badge">made up</span>' : ""}</span><span class="small quiet">${esc(c.expect)}</span></button>`).join("")}</div>
  </section></div>`;
  $("#one").onsubmit = attempt(async (e) => { const f = Object.fromEntries(new FormData(e.target)); const { channel, ...prospect } = f; go(`/runs/${(await api("/api/runs", "POST", { prospect, channel })).id}`); });
  main.querySelectorAll("[data-case]").forEach((b) => b.onclick = attempt(async () => go(`/runs/${(await api("/api/runs", "POST", { case: b.dataset.case })).id}`)));
  const list = $("#many form");
  $("input[type=file]", list).onchange = async (e) => { const f = e.target.files[0]; if (f) list.text.value = await f.text(); };
  list.onsubmit = attempt(async () => { const r = await api("/api/runs/csv", "POST", { text: list.text.value, channel: list.channel.value }); toast(`${plural(r.started.length, "prospect")} started.${r.skipped.length ? ` ${plural(r.skipped.length, "line")} skipped: ${r.skipped[0].why}` : ""}`); if (r.started.length) go("/dashboard"); });
}

// Some hosts only work while a request is open. There, this page asks for the work and waits.
const driving = new Set();
async function drive(id) {
  if (!boot.held || driving.has(id) || driving.size >= 3) return;
  driving.add(id);
  try { await api(`/api/runs/${id}/work`, "POST"); } catch { /* The next look at the run tries again. */ }
  setTimeout(() => driving.delete(id), 1500);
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
    if (run.busy) { drive(id); timer = setTimeout(tick, boot.held ? 900 : 450); }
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
    <div class="head"><div><h1>${esc(p.name || p.company)}</h1><p class="quiet">${esc([(per && per.role) || p.role, p.company].filter(Boolean).join(", "))}${run.site_found ? `. <span class="small">Website found by the app: ${esc(p.website)}</span>` : ""}</p></div><span class="badge">${esc(how)}</span></div>
    ${run.busy ? liveView(run, active) : ""}
    ${run.status === "failed" ? `<section class="sheet stack"><h2>It stopped</h2><p>${esc(run.headline)}</p><button class="btn main" id="retry">Try again</button></section>` : ""}
    ${run.question ? question(run) : ""}
    ${run.status === "rejected" ? `<section class="sheet stack"><h2>${esc(run.headline)}</h2><a class="btn" href="/" data-go>Next prospect</a></section>` : ""}
    ${run.notice ? `<p class="tip">${esc(run.notice)}</p>` : ""}
    ${run.stale ? `<section class="sheet ask"><h2>This was checked more than a week ago</h2><p class="lede">People change jobs and news breaks. Check it again before you approve it.</p><button class="btn main gap" id="recheck">Check again</button></section>` : ""}
    ${done ? desk(run) : ""}
    ${!run.busy && run.hooks.length ? hooksList(run) : ""}
    ${!run.busy && per ? identity(run) : ""}
    ${!run.busy ? `<details class="sheet"><summary>Everything that happened</summary><ul class="log">${boot.steps.flatMap(([k, label]) => run.steps[k].log.map((l) => `<li class="${esc(l.tone)}"><b>${esc(label)}</b> ${esc(l.text)}</li>`)).join("")}${run.history.map((h) => `<li><b>${esc(h.who)}</b> ${esc(h.what)}, ${esc(when(h.at))}</li>`).join("")}</ul></details>
    <button class="btn plain" id="delete">Delete this run</button>` : ""}
  </div></div>`;
  wire(run);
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
    ${q.again ? `<p class="small quiet gap">Worth another look after ${new Date(q.again).toLocaleDateString(undefined, { day: "numeric", month: "long" })}.</p>` : ""}
    ${q.options.length ? `<div class="choices">${q.options.map((o) => `<button class="choice" data-answer="${esc(o.id)}"><b>${esc(o.label)}</b><span>${esc(o.detail)}</span>${o.quote ? `<span class="said">“${esc(o.quote)}”</span>` : ""}</button>${link(o.url) ? `<a class="small see" href="${link(o.url)}" target="_blank" rel="noopener noreferrer" aria-label="See the source for ${esc(o.label)}">See the source</a>` : ""}`).join("")}</div>` : ""}
    ${canPaste ? noteForm() : ""}</section>`;
}
const noteForm = () => `<form id="note" class="stack gap"><label>Paste something the app couldn't see<textarea name="text" required placeholder="A LinkedIn post, a line from a call"></textarea></label><button class="btn">Judge this too</button></form>`;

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

// The message as plain text, with the same paragraphs as on the screen.
function plainText(run, subject = true) {
  const d = run.drafts[run.channel], t = d.sentences.map((s) => s.text);
  const body = run.channel === "email" && t.length > 3 ? [t[0], t.slice(1, -1).join(" "), t.at(-1)].join("\n\n") : t.join(" ");
  return (subject && d.subject ? `Subject: ${d.subject}\n\n` : "") + body;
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
  const tabs = Object.entries(boot.channels).map(([k]) => `<button role="tab" aria-selected="${k === c}" data-channel="${k}" ${k === "followup" && !run.followup ? 'disabled title="Needs a second hook that passed"' : ""}>${short[k]}</button>`).join("");
  const body = d.sentences.map((s) => s.source === d.hook ? `<mark data-link>${esc(s.text)}</mark>` : /^S\d/.test(s.source || "") ? `<span class="sold" title="From what you said about your product">${esc(s.text)}</span>` : esc(s.text));
  const paras = c === "email" && body.length > 3 ? [body[0], body.slice(1, -1).join(" "), body.at(-1)] : [body.join(" ")];
  const bad = d.checks.filter((x) => !x.ok), ok = d.checks.filter((x) => x.ok), approved = run.status === "approved";
  return `<div class="desk"><section aria-label="Message"><div class="tabs" role="tablist">${tabs}</div><div class="sheet">
    ${run.advice ? `<p class="small quiet">${run.advice.channel === c ? "Suggested. " : `The app suggested: ${esc(boot.channels[run.advice.channel])}. `}${esc(run.advice.why)}</p>` : ""}
    <div class="letter gap" id="letter">${d.subject ? `<p class="subject">${esc(d.subject)}</p>` : ""}${paras.map((x) => `<p>${x}</p>`).join("")}</div>
    <form id="editor" class="stack hide">${d.subject || ["email", "followup"].includes(c) ? `<label>Subject<input name="subject" value="${esc(d.subject)}"></label>` : ""}<label>Message<textarea name="text" rows="8">${esc(d.sentences.map((s) => s.text).join(" "))}</textarea></label><label class="tick"><input type="checkbox" name="vouched"><span>I added facts the app can't see, and I vouch for them</span></label><div id="live"></div><div class="row"><button class="btn main">Save changes</button><button type="button" class="btn plain" id="cancel">Cancel</button></div></form>
    <div class="actions stack" id="actions">
      ${run.care && !approved ? `<div class="tip"><b>Handle with care.</b> ${run.care.news.map((n) => `${esc(n.what)}, ${esc(n.when)}`).join(". ")}. The message stays off it and avoids words that would hurt.<label class="tick gap"><input type="checkbox" id="read"><span>I've read the message with this in mind</span></label></div>` : ""}
      ${approved ? `<p><b>Approved.</b> The app sends nothing. Copy it and send it yourself.</p><div class="row"><button class="btn main" id="copy">Copy draft</button>${["email", "followup"].includes(c) ? `<a class="btn" id="mail" href="mailto:?subject=${encodeURIComponent(d.subject)}&body=${encodeURIComponent(plainText(run, false))}">Open in mail app</a>` : ""}<button class="btn plain" id="reopen">Change it</button></div>`
      : `<div class="row"><button class="btn main" id="approve">Approve</button><button class="btn" id="copy">Copy draft</button><button class="btn" id="edit">Edit</button><button class="btn plain" id="ask">Ask for a change</button><button class="btn plain" id="reject">Turn down</button></div>
      <form id="change" class="stack hide"><label>What should change?<input name="text" required maxlength="400" placeholder="Shorter, and ask about the timing"></label><button class="btn">Rewrite it</button></form>
      <form id="no" class="stack hide"><label>Why? <span class="quiet">optional</span><input name="text" maxlength="120"></label><div class="row"><button class="btn">Turn down</button><button type="button" class="btn plain" id="optout">They asked not to be contacted</button></div></form>`}
    </div></div></section>
    <section class="stack" aria-label="Evidence"><div class="sheet" id="proof"><h2>What it rests on</h2><p class="quote"><mark data-link>“${esc(h.quote)}”</mark></p>
      <p>${esc(h.level_name)}, ${esc(h.when)}. ${link(h.url) ? `<a href="${link(h.url)}" target="_blank" rel="noopener noreferrer">${esc(h.source_title)}</a>` : esc(h.source_title)}</p>
      <p class="gap"><b>Why it matters to them.</b> ${esc(h.why)}</p>${h.via_search ? '<p class="small quiet gap">The words were checked against the copy the search engine keeps of this page.</p>' : ""}</div>
    <div class="sheet"><h2>${bad.length ? `${plural(bad.length, "check")} to look at` : `All ${ok.length} checks passed`}</h2><ul class="checks gap">${bad.map((x) => `<li class="no">${esc(x.label)}<span>${esc(x.problem)}${x.fix ? ` ${esc(x.fix)}` : ""}</span></li>`).join("")}${ok.map((x) => `<li>${esc(x.label)}</li>`).join("")}</ul>${d.edited ? '<p class="small quiet gap">You edited this message. Code checked your version. The second reader hasn\'t seen it.</p>' : d.rewrites ? '<p class="small quiet gap">The first version was turned down and written again.</p>' : ""}</div></section></div>`;
}

function hooksList(run) {
  const chosen = run.hooks.filter((h) => !h.failed).length;
  return `<section><h2>${chosen ? "Every hook it considered" : "What it found, and why none of it is good enough"}</h2><p class="small quiet">${plural(chosen, "hook")} passed, ${run.hooks.length - chosen} turned down. Points are out of 100, and ${boot.seller.weights.enough} is the least.</p>
  <ol class="hooks" >${run.hooks.map((h) => `<li class="${h.failed ? "out" : ""} ${h.id === run.pick ? "chosen" : ""}"><div class="pts">${h.points.total}<small>points</small></div><div><h3>${esc(h.headline)}</h3><p class="small quiet">${esc(h.level_name)}, ${esc(h.when)}, ${esc(h.publisher)}</p>${h.failed ? `<p class="why-not small">${esc(h.failed.why)}</p>` : ""}
    <details class="small"><summary>Show the evidence</summary>${h.quote ? `<p class="quote">“${esc(h.quote)}”</p>` : '<p class="gap">The words aren\'t shown, because this is private.</p>'}${link(h.url) ? `<p><a href="${link(h.url)}" target="_blank" rel="noopener noreferrer">${esc(h.source_title)}</a></p>` : ""}
    <div class="parts">${[["relevance", "Matters to their job"], ["fit", "Leads to what you sell"], ["closeness", "How personal"], ["freshness", "How fresh"]].map(([k, l]) => `<div><b>${h.points[k]}</b>${l}</div>`).join("")}</div>
    <ul class="checks">${h.gates.map((g) => `<li class="${g.ok ? "" : "no"}">${esc(g.label)}</li>`).join("")}</ul></details></div>
    <div class="row">${!h.failed && h.id !== run.pick && run.status === "ready" ? `<button class="btn" data-pick="${h.id}">Use this one</button>` : h.id === run.pick ? '<span class="badge">In use</span>' : ""}</div></li>`).join("")}</ol>
  ${run.status === "ready" ? `<details class="sheet gap"><summary>Know something the app couldn't see?</summary>${noteForm()}</details>` : ""}</section>`;
}

function wire(run) {
  const id = run.id, post = (a, b = {}) => api(`/api/runs/${id}/${a}`, "POST", b), on = (s, f) => { const el = $(s); if (el) el.onclick = attempt(f); };
  const again = () => { clearTimeout(timer); return refresh(); };
  main.querySelectorAll("[data-answer]").forEach((b) => b.onclick = attempt(async () => { const r = await post("answer", { option: b.dataset.answer }); if (r.prefill) { sessionStorage.setItem("prefill", JSON.stringify(r.prefill)); go("/"); toast(r.say || "Add what you know about their new job."); } else if (r.id !== id) go(`/runs/${r.id}`); else await again(); }));
  main.querySelectorAll("[data-channel]").forEach((b) => b.onclick = attempt(async () => { if (b.dataset.channel !== run.channel) { await post("write", { channel: b.dataset.channel }); await again(); } }));
  main.querySelectorAll("[data-pick]").forEach((b) => b.onclick = attempt(async () => { await post("pick", { option: b.dataset.pick }); await again(); }));
  main.querySelectorAll("[data-feedback]").forEach((b) => b.onclick = attempt(async () => { await post("feedback", { value: b.dataset.feedback }); toast("Noted. It counts on the dashboard."); await again(); }));
  main.querySelectorAll("[data-link]").forEach((m) => { const set = (v) => main.querySelectorAll("[data-link]").forEach((x) => x.classList.toggle("hot", v)); m.onmouseenter = () => set(true); m.onmouseleave = () => set(false); });
  on("#recheck", async () => { await post("recheck"); await again(); });
  on("#retry", async () => { await post("retry"); await again(); });
  on("#delete", async () => { if (confirm("Delete this run? It can't be brought back.")) { await api(`/api/runs/${id}`, "DELETE"); go("/dashboard"); } });
  on("#approve", async () => { await post("approve", { value: $("#read")?.checked ? "read" : "" }); await again(); });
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
  const note = $("#note"); if (note) note.onsubmit = attempt(async () => { await post("note", { text: note.text.value }); await again(); });
  const ch = $("#change"); if (ch) ch.onsubmit = attempt(async () => { await post("write", { channel: run.channel, text: ch.text.value }); await again(); });
  const no = $("#no"); if (no) no.onsubmit = attempt(async () => { await post("reject", { text: no.text.value }); await again(); });
  const ed = $("#editor");
  if (ed) {
    const show = (v) => { ed.classList.toggle("hide", !v); $("#letter").classList.toggle("hide", v); $("#actions").classList.toggle("hide", v); };
    on("#edit", () => { show(true); ed.text.focus(); }); $("#cancel").onclick = () => show(false);
    let t; const values = () => ({ subject: ed.subject?.value || "", text: ed.text.value, vouched: ed.vouched.checked });
    ed.oninput = () => { clearTimeout(t); t = setTimeout(async () => { try { const { checks } = await post("check", values()); const bad = checks.filter((c) => !c.ok); $("#live").innerHTML = `<ul class="checks">${bad.map((c) => `<li class="no">${esc(c.label)}<span>${esc(c.problem)}</span></li>`).join("") || "<li>Every check still passes</li>"}</ul>`; } catch {} }, 350); };
    ed.onsubmit = attempt(async () => { await post("edit", values()); await again(); toast("Changes saved."); });
  }
}

// Dashboard --------------------------------------------------------------------------------
const STATE = { queued: "Waiting to start", working: "Working", question: "Needs your answer", ready: "Ready to review", approved: "Approved", rejected: "Turned down", held: "No message written", stopped: "Stopped", failed: "Failed" };
let filter = "all";
async function dashboard() {
  title("Dashboard"); current = "dashboard";
  const [s, runs] = await Promise.all([api("/api/stats"), api("/api/runs")]);
  if (current !== "dashboard") return;
  if (!runs.length) { main.innerHTML = `<h1>No runs yet</h1><p class="lede">Runs, results and what they cost in time show up here.</p><div class="row gap"><button class="btn main" id="fill">Fill it with the examples</button><a class="btn" href="/" data-go>Start with a prospect</a></div><p class="small quiet gap">Runs belong to the browser that starts them, so a new visitor starts with an empty dashboard.</p>`; $("#fill").onclick = attempt(async () => { await api("/api/runs/examples", "POST"); dashboard(); }); return; }
  const id = s.identity, saved = s.seconds ? Math.max(0, Math.round(s.timed * (boot.byHand - s.seconds / 60))) : 0;
  const groups = { all: "All", todo: "Needs you", approved: "Approved", none: "No message", failed: "Failed" };
  const inGroup = (r) => filter === "all" || (filter === "todo" && ["ready", "question"].includes(r.status)) || (filter === "approved" && r.status === "approved") || (filter === "none" && ["held", "stopped", "rejected"].includes(r.status)) || (filter === "failed" && r.status === "failed");
  const most = Math.max(1, ...s.turned_down.map(([, n]) => n));
  main.innerHTML = `<div class="head"><div><h1>${s.waiting ? `${plural(s.waiting, "prospect")} ${s.waiting === 1 ? "needs" : "need"} you` : "Nothing is waiting for you"}</h1><p class="quiet">${plural(s.runs, "run")} on this desk, ${s.live} live</p></div><div class="row"><a class="btn" href="/api/export.csv" download>Download approved messages</a></div></div>
  <div class="facts">
    <div><b>${s.seconds ? `${Math.round(s.seconds)} s` : "–"}</b>${s.seconds ? `typical time from name to draft in live runs. By hand it takes about ${boot.byHand} minutes, so that's about ${saved} minutes saved` : "typical time from name to draft. It counts live runs only, not the saved examples"}.</div>
    <div><b>${s.approved ? `${s.unedited} of ${s.approved}` : "–"}</b>approved messages went out without an edit</div>
    <div><b>${s.stopped} of ${s.done}</b>runs were stopped or questioned before a message was written</div>
    <div><b>${id.checked ? `${id.wrong} of ${id.checked}` : "–"}</b>${id.checked ? "confirmed people turned out wrong when you checked. It should be zero." : "confirmed people checked by hand so far. Open a run and say if it's the right person."}</div>
  </div>
  ${s.turned_down.length ? `<section class="gap"><h2>Why hooks were turned down</h2><p class="small quiet">${s.turned_down.reduce((a, [, n]) => a + n, 0)} of ${s.hooks} hooks never made it into a message</p><ul class="bars gap">${s.turned_down.map(([k, n]) => `<li><span>${esc(k)}</span><i data-w="${(n / most) * 100}"></i><span>${n}</span></li>`).join("")}</ul></section>` : ""}
  <section class="gap"><div class="head"><h2>Runs</h2><div class="tabs">${Object.entries(groups).map(([k, v]) => `<button aria-selected="${k === filter}" data-filter="${k}">${v}</button>`).join("")}</div></div>
  <div class="scroll"><table class="table"><thead><tr><th>Prospect</th><th>Status</th><th class="opt">What happened</th><th class="opt">Time</th><th class="opt">Started</th></tr></thead><tbody>${runs.filter(inGroup).map((r) => `<tr><td><a href="/runs/${r.id}" data-go><b>${esc(r.name)}</b></a><br><span class="small quiet">${esc([r.role, r.company].filter(Boolean).join(", "))}${r.mode === "saved" ? " (example)" : ""}</span></td><td><span class="state ${r.status}">${STATE[r.status]}</span></td><td class="opt">${esc(r.headline)}</td><td class="opt nowrap">${r.seconds ? `${r.seconds} s` : ""}</td><td class="opt nowrap">${esc(when(r.created))}</td></tr>`).join("") || '<tr><td colspan="5">Nothing in this group.</td></tr>'}</tbody></table></div></section>`;
  main.querySelectorAll("[data-w]").forEach((i) => { i.style.width = `${i.dataset.w}%`; });
  main.querySelectorAll("[data-filter]").forEach((b) => b.onclick = () => { filter = b.dataset.filter; dashboard(); });
  const open = runs.filter((r) => ["queued", "working"].includes(r.status));
  open.slice().reverse().forEach((r) => drive(r.id));
  if (open.length) timer = setTimeout(() => current === "dashboard" && dashboard(), 1500);
}

// Do not contact ---------------------------------------------------------------------------
async function contacts() {
  title("Do not contact");
  const list = await api("/api/contacts");
  main.innerHTML = `<h1>People and companies to leave alone</h1><p class="lede">This list is checked first, before anything is looked up. In a company it would come from your CRM.</p>
  <div class="start gap"><form class="sheet stack" id="add"><h2>Add someone</h2><div class="pair"><label>Name <span class="quiet">or leave empty for the whole company</span><input name="name"></label><label>Company<input name="company"></label></div>
  <label>Why<select name="status">${Object.entries(boot.statuses).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("")}</select></label><div class="pair"><label>Looked after by <span class="quiet">optional</span><input name="owner"></label><label>Note <span class="quiet">optional</span><input name="note"></label></div><button class="btn main">Add to the list</button></form>
  <div>${list.length ? `<table class="table"><thead><tr><th>Who</th><th>Why</th><th></th></tr></thead><tbody>${list.map((c) => `<tr><td><b>${esc(c.name || "Everyone")}</b><br><span class="small quiet">${esc(c.company)}</span></td><td>${esc(boot.statuses[c.status])}${c.note ? `<br><span class="small quiet">${esc(c.note)}</span>` : ""}</td><td><button class="btn plain" data-off="${c.id}" aria-label="Remove ${esc(c.name || c.company)}">Remove</button></td></tr>`).join("")}</tbody></table>` : '<p class="quiet">The list is empty. When somebody asks you to stop, add them here, or use “They asked not to be contacted” when you turn a message down.</p>'}</div></div>`;
  $("#add").onsubmit = attempt(async (e) => { await api("/api/contacts", "POST", Object.fromEntries(new FormData(e.target))); toast("Added to the list."); await contacts(); });
  main.querySelectorAll("[data-off]").forEach((b) => b.onclick = attempt(async () => { await api(`/api/contacts/${b.dataset.off}`, "DELETE"); await contacts(); }));
}

// What you sell ----------------------------------------------------------------------------
function sellerPage(draft) {
  title("What you sell");
  const s = draft || boot.seller, w = s.weights;
  const problem = (p, i) => `<div class="block" data-problem><input type="hidden" name="id" value="${esc(p.id)}"><label>Problem ${i + 1}, in the buyer's words<input name="name" value="${esc(p.name)}"></label><label>Signs of it <span class="quiet">phrases people use, separated by commas</span><textarea name="signals" rows="2">${esc(p.signals.join(", "))}</textarea></label><div class="fns">${Object.entries(boot.functions).map(([k, v]) => `<label class="tick"><input type="checkbox" name="fn" value="${k}" ${p.functions.includes(k) ? "checked" : ""}><span>${esc(v)}</span></label>`).join("")}</div></div>`;
  const num = (g, k, l) => `<label>${l}<input type="number" min="0" max="60" data-g="${g}" data-k="${k}" value="${w[g][k]}"></label>`;
  main.innerHTML = `<h1>What you sell</h1><p class="lede">Every hook is judged against this. ${s.sample ? "Loopback is a made-up product, so the examples claim nothing about a real one. Replace it with yours." : ""}</p>
  <form id="read" class="sheet stack gap"><label>Describe your product and who buys it <span class="quiet">and let the AI fill in the rest for you to check</span><textarea name="text" placeholder="What it does, who it's for, and what they struggle with before they have it"></textarea></label><button class="btn" ${boot.keys.ai ? "" : "disabled"}>Fill in the form</button>${boot.keys.ai ? "" : '<p class="small quiet">Needs an AI key on this server. You can fill in the form by hand.</p>'}</form>
  <form id="seller" class="settings"><fieldset><legend>The basics</legend><div class="stack"><div class="pair"><label>Product or company<input name="company" value="${esc(s.company)}" required></label><label>Who signs<input name="sender" value="${esc(s.sender)}" required></label></div><label>What it does, in one sentence <span class="quiet">The message uses this almost word for word</span><input name="one_line" value="${esc(s.one_line)}" required></label>
  <label>Results you can prove <span class="quiet">one per line. Leave empty rather than guess</span><textarea name="proofs" rows="2">${esc(s.proofs.join("\n"))}</textarea></label><label>Phrases never to use <span class="quiet">one per line, on top of the built-in list</span><textarea name="never_say" rows="2">${esc(s.never_say.join("\n"))}</textarea></label></div></fieldset>
  <fieldset><legend>Problems you solve</legend><div id="problems">${s.problems.map(problem).join("")}</div><button type="button" class="btn" id="more">Add a problem</button></fieldset>
  <fieldset><legend>How hooks are scored</legend><p class="lede">These are judgements, not measurements. Tune them when you know which messages get replies.</p><div class="weights gap">${num("relevance", "direct", "About their own job")}${num("relevance", "adjacent", "Touches their job")}${num("fit", "names_it", "Names a problem you solve")}${num("fit", "makes_it_likely", "Makes it likely")}${num("closeness", "own_words", "Their own words")}${num("closeness", "they_discussed", "They spoke about it")}${num("closeness", "their_action", "They did it")}${num("closeness", "their_team", "Their team")}${num("closeness", "their_company", "Their company")}${num("freshness", "30", "Up to 30 days old")}${num("freshness", "90", "Up to 90 days old")}${num("freshness", "180", "Up to 180 days old")}${num("freshness", "365", "Older")}<label>Least points to write at all<input type="number" min="1" max="100" id="enough" value="${w.enough}"></label></div></fieldset>
  <div class="row gap"><button class="btn main">Save</button><button type="button" class="btn plain" id="reset">Go back to the sample product</button></div></form>`;
  const f = $("#seller"), lines = (v) => v.split("\n").map((x) => x.trim()).filter(Boolean);
  $("#more").onclick = () => { const n = main.querySelectorAll("[data-problem]").length; if (n < 8) $("#problems").insertAdjacentHTML("beforeend", problem({ id: `p${n + 1}`, name: "", signals: [], functions: [] }, n)); };
  $("#read").onsubmit = attempt(async (e) => { const r = await api("/api/seller/read", "POST", { text: e.target.text.value }); sellerPage(r); toast("Filled in. Check it, then save."); });
  f.onsubmit = attempt(async () => {
    const weights = structuredClone(w); main.querySelectorAll("[data-g]").forEach((i) => { weights[i.dataset.g][i.dataset.k] = Number(i.value); }); weights.enough = Number($("#enough").value);
    const problems = [...main.querySelectorAll("[data-problem]")].map((b) => ({ id: $("[name=id]", b).value, name: $("[name=name]", b).value, signals: $("[name=signals]", b).value.split(","), functions: [...b.querySelectorAll("[name=fn]:checked")].map((x) => x.value) }));
    boot.seller = await api("/api/seller", "PUT", { company: f.company.value, sender: f.sender.value, one_line: f.one_line.value, proofs: lines(f.proofs.value), never_say: lines(f.never_say.value), problems, weights }); toast("Saved. New runs use it.");
  });
  $("#reset").onclick = attempt(async () => { boot.seller = await api("/api/seller", "PUT", { reset: true }); sellerPage(); toast("The sample product is back."); });
}

// How it works -----------------------------------------------------------------------------
function how() {
  title("How it works");
  main.innerHTML = `<div class="how"><h1>It never writes to the wrong person, or for the wrong reason</h1><p class="lede">That's the aim, and every step below exists to serve it. AI reads and writes. Plain code decides, so the same evidence always gives the same answer.</p>
  <ol class="gap">${[
    ["May we write?", "Code", "Checks opt-outs, customers and colleagues' deals before anything is looked up."],
    ["Right person?", "AI reads, code decides", "Starts from the company's website, not from the name. It reads the team page the way a visitor sees it, because former leaders often stay in the page's code. Then an independent source has to agree. Copies of one press release count as one source. If that fails, you decide."],
    ["What's new?", "AI reads", "Looks at interviews, podcasts, talks, video, news, filings and the company's job board. The job board matters most for people who never gave an interview."],
    ["Is it true?", "Code", "Compares each quote with the page, word for word. Drops anything undated, too old, about a namesake, or from an earlier job."],
    ["Which hook?", "Code", "Gives points for four things: does it matter to their job, does it lead to what you sell, how personal is it, how fresh is it. Bad news is never a reason to write. If nothing is good enough, nothing gets written."],
    ["The message", "AI writes, code checks", "One hook, one channel. Code checks every name and number. Then a second AI reads it as the person who would get it. One rewrite if something is wrong."],
    ["Your call", "You", "Edit, ask for a change, approve or turn it down. The app never sends anything."]].map(([a, b, c]) => `<li><b>${a}</b><span class="badge">${b}</span><p>${c}</p></li>`).join("")}</ol>
  <h2 class="gap">What it assumes</h2><ul>${["A prospect is a named person at a company. If you only know the company, it suggests who to pick.", "LinkedIn stays closed. Its terms forbid automated reading, so you paste what you see there.", "It looks only at working life. Health, family, religion and private accounts are never a reason to write, and private reasons for leaving a job aren't repeated.", "A business challenge is fair to mention. Job cuts, lawsuits and accidents are not.", "The points are a judgement. They can be changed under “What you sell”."].map((x) => `<li>${x}</li>`).join("")}</ul>
  <h2 class="gap">What it can't do</h2><ul>${["Read pages behind a login or a paywall, or listen to a podcast. For podcasts it uses the published description.", "Find much about people in small private companies. Then it asks you, or writes nothing.", "Find email addresses. It leaves that to you."].map((x) => `<li>${x}</li>`).join("")}</ul></div>`;
}

route();

"""Runs the seven steps in order, writes down what each one does, and stops whenever a person has to decide."""
import asyncio
import re
import time
import traceback
from datetime import date

from . import cases, config, crm, db, meter, profile, seller
from .llm import AIProblem, ask
from .rules import dates, drafts, names, situation
from .rules.score import channel_for
from .rules.text import around, without_steering
from .sources import apis, linkedin, social
from .sources import page as pages
from .steps import closer, draft, identity, records, research, who

STEPS = [("records", "May we write?"), ("person", "Right person?"), ("research", "What's new?"), ("proof", "Is it true?"), ("hook", "Which hook?"), ("draft", "The message"), ("review", "Your call")]
STEP_LIMIT = 170  # Seconds for one step.
RECENT_DAYS = 60  # Don't write to the same person again within this time without a second thought.
WATCH_DAYS = 45  # Somebody without a good reason gets another look after this.
FRESH_DAYS = 7  # After this, a finished check is no longer proof of who works where.
BEAT, SILENCE = 6, 35  # Seconds between signs of life, and how long without one before somebody else may take a run over.
_slots = asyncio.Semaphore(max(3, config.BULK_AT_ONCE))
_tasks: dict[str, asyncio.Task] = {}


class Brain:
    """The AI for one run. A saved example has written answers ready, used only if no live AI can answer."""

    def __init__(self, run: dict, say):
        self.case = cases.get(run["case"]) if run.get("case") else None
        self.run, self.say = run, say

    @property
    def can_read(self) -> bool:
        return config.HAS_AI or bool(self.case)

    async def ask(self, task, shape, system, prompt, *, write=False):
        self.run["calls"] = self.run.get("calls", 0) + 1
        if config.HAS_AI and not self.run.get("prepared"):
            try:
                self.run["ai"] = "live"
                return await ask(shape, system, prompt, write=write)
            except AIProblem as e:
                if not self.case or self.case["ai"].get(task) is None:
                    raise
                self.say(f"{e} Using the saved answer for this example", "warn")
        if not self.case:
            raise AIProblem("No AI key is set, so no message can be written. Add GEMINI_API_KEY in the app's settings.")
        if not task.startswith(("identity", "who")) and self.run.get("seller", {}).get("id", "loopback") != self.case.get("seller", "loopback"):
            raise AIProblem("The written answers of this example belong to another seller, so this needs the live AI. Try again in a minute.")
        self.run["ai"] = "saved"
        saved = self.case["ai"].get(task) or (self.case["ai"].get("cold") if task.startswith("cold:") else None)
        if saved is None:
            raise AIProblem("This saved example has no answer for that. It needs an AI key.")
        await asyncio.sleep(0 if self.run.get("shipped") else config.PACE)
        return shape.model_validate(cases.fill(saved, self.run))


def blank(prospect: dict, channel: str, *, mode="live", case=None) -> dict:
    return {"status": "queued", "mode": mode, "case": case, "prospect": prospect, "channel": channel, "next": "records", "headline": "Waiting to start",
            "steps": {k: {"state": "waiting", "result": "", "log": [], "ms": 0} for k, _ in STEPS}, "person": None, "question": None, "docs": {}, "hooks": [], "care": None,
            "drafts": {}, "advice": None, "allowed": False, "vouched": False, "calls": 0, "ai": None, "working_ms": 0, "history": [], "feedback": None}


def start(desk: str, run: dict) -> None:
    run["status"] = "queued"
    db.save_run(run)
    if config.HELD:
        return  # The browser asks for the work next, through hold().
    old = _tasks.get(run["id"])
    if old and not old.done():
        return
    t = asyncio.create_task(_work(desk, run["id"]))
    _tasks[run["id"]] = t
    t.add_done_callback(lambda _: _tasks.pop(run["id"], None))


async def hold(desk: str, rid: str) -> bool:
    """Does the run inside this request. False if there is nothing to do or somebody else is on it.
    A sign of life every few seconds keeps the claim. If a refresh or a crash ends this request, the next one takes over soon."""
    ticket = db.claim(rid, SILENCE) if config.HELD else None
    if not ticket:
        return False
    work = None
    try:
        run = db.get_run(desk, rid)
        if not run or run["status"] not in ("queued", "working"):
            return False
        work = asyncio.create_task(_work(desk, rid))
        while True:
            done, _ = await asyncio.wait({work}, timeout=BEAT)
            if done:
                work.result()
                return True
            ticket = db.renew(rid, ticket)
            if not ticket:  # This server was asleep, and another one has taken over.
                return False
    finally:
        if work and not work.done():
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)
        if ticket:
            db.release(rid, ticket)


def busy(rid: str) -> bool:
    return rid in _tasks and not _tasks[rid].done()


def note(run: dict, who: str, what: str) -> None:
    run["history"].append({"at": time.time(), "who": who, "what": what})


def keep(run: dict) -> None:
    """Progress that somebody may be watching. Nobody watches the examples that are prepared in one go."""
    if not run.get("shipped"):
        db.save_run(run)


async def prepare(desk: str, runs: list[dict]) -> int:
    """Example runs, finished before anybody sees them. They're made on a desk no browser can name, then handed over together."""
    aside = f"made:{desk}"
    for run in runs:
        run["shipped"] = True
        await _work(aside, db.add_run(aside, run)["id"])
    db.hand_over(aside, desk)
    return len(runs)


async def _work(desk: str, rid: str) -> None:
    async with _slots:
        run = db.get_run(desk, rid)
        if not run or run["status"] not in ("queued", "working"):  # Deleted, or paused while it waited for its turn.
            return
        run["status"] = "working"
        meter.begin(run.setdefault("used", {}))
        begun = time.time()
        step = run["next"]
        try:
            while run["next"] and run["status"] == "working":
                step = run["next"]
                s = run["steps"][step]
                s.update(state="working", log=[], result="", at=time.time())
                for k in [k for k, _ in STEPS][[k for k, _ in STEPS].index(step) + 1:]:
                    run["steps"][k].update(state="waiting", result="", log=[], ms=0)
                run["headline"] = dict(STEPS)[step]

                def say(text, tone="info", s=s):
                    s["log"].append({"text": text, "tone": tone, "ms": int((time.time() - s["at"]) * 1000)})
                    keep(run)

                keep(run)
                if run["mode"] == "saved" and not run.get("shipped"):
                    await asyncio.sleep(config.PACE)  # Long enough to follow each step on screen.
                async with asyncio.timeout(STEP_LIMIT if not config.HELD else max(5, min(STEP_LIMIT, 280 - (time.time() - begun)))):
                    await RUN[step](desk, run, say, Brain(run, say))
                s["ms"] = int((time.time() - s["at"]) * 1000)
                if s["state"] == "working":
                    s["state"] = "done"
                keep(run)
        except AIProblem as e:
            fail(run, step, str(e))
        except TimeoutError:
            fail(run, step, "This step took too long, so it was stopped. Try again and it carries on from here.")
        except asyncio.CancelledError:
            raise
        except Exception:
            traceback.print_exc()
            fail(run, step, "Something went wrong on our side. Run it again.")
        run["working_ms"] += int((time.time() - begun) * 1000)
        db.save_run(run)


def fail(run, step, message):
    run["steps"][step].update(state="failed", result=message)
    run.update(status="failed", headline=message)
    note(run, "App", message)


def finish(run, step, result, state="done"):
    run["steps"][step].update(result=result, state=state)


# 1 -----------------------------------------------------------------------------------------
async def _records(desk, run, say, brain):
    say("Checking the do-not-contact list, customers and open deals")
    contacts = db.contacts(desk) + (cases.CONTACTS if run["mode"] == "saved" else [])
    if run["mode"] == "live":
        try:
            if known := await crm.look(desk, run["prospect"]):
                say(f"HubSpot knows {len(known)} {'thing' if len(known) == 1 else 'things'} that matter here")
                contacts = contacts + known
        except crm.Trouble as e:  # Somebody may have opted out there, so not knowing means not going on.
            raise AIProblem(f"{e} So nobody can say if this person is a customer or has opted out. Nothing was looked up.")
    stop = records.check(run["prospect"], contacts, seller_of(desk, run))
    if not stop and run["mode"] == "live" and run["prospect"]["name"] and not run.get("again_of"):
        stop = records.recent(run, db.runs(desk), RECENT_DAYS)
    if stop and not (stop["can_go_on"] and run["allowed"]):
        opts = ([{"id": "allow", "label": "Go on anyway", "detail": "Your decision is written into the run's history."}] if stop["can_go_on"] else []) + [identity.drop()]
        run.update(status="question" if stop["can_go_on"] else "stopped", headline=stop["title"], question={"kind": stop["kind"], "title": stop["title"], "text": stop["text"], "options": opts if stop["can_go_on"] else []})
        finish(run, "records", stop["title"], "stopped")
        note(run, "Code", stop["title"])
        return
    finish(run, "records", "You chose to go on" if stop else "Nothing stands in the way")
    run["next"] = "person" if not run.get("person_fixed") else "research"


async def _linkedin(run, say) -> None:
    """Every live prospect is looked up, whatever else is known. If it fails, the run goes on without it and says so."""
    p = run["prospect"]
    try:
        li = await linkedin.look(p["name"], p["company"], p["role"], p["website"], p.get("linkedin", ""))
    except Exception as e:
        run["linkedin"] = {"down": True}
        say(f"LinkedIn couldn't be searched. {e if isinstance(e, apis.SearchDown) else 'The search failed.'} Going on without it", "warn")
        return
    run["linkedin"] = {k: li[k] for k in ("profile", "posts", "others", "moved")}
    lp, mine = li["profile"], [x for x in li["posts"] if x["kind"] == "post"]
    if lp:
        say(f"LinkedIn profile found: “{lp['headline'][:120] or lp['name']}”", "good" if lp["here"] else "warn")
    else:
        say(f"No LinkedIn profile that the search engine shows fits {p['name']} at {p['company']}" + (f". {li['others']} other people have this name" if li["others"] > 1 else ". One other person has this name" if li["others"] else ""))
    if li["posts"]:
        say(f"{len(mine)} of their own public posts, {len(li['posts']) - len(mine)} from the company")


# 2 -----------------------------------------------------------------------------------------
async def _person(desk, run, say, brain):
    p, today = run["prospect"], date.today()
    case, looked, unplaced = brain.case, [], []
    pointed = bool(p.get("linkedin") and p["company"])  # A profile and a company say who is meant. Everything after this is still checked.
    if not p["website"] and not run.get("chosen") and not pointed and p["name"] and not run["vouched"] and not profile.says(p.get("note", "")):
        docs = cases.people(case) if case else await who.look(p, say, unplaced)
        looked = docs
        found = await who.find(brain, p, docs, today)
        others = [o for o in found if not names.same_company(o["company"], p["company"])]
        if others and p["company"] and found[0]["now"] and found[0]["sources"] >= 3 and names.same_company(found[0]["company"], p["company"]) and all(o["sources"] < 2 or not o["now"] for o in others):
            others = []  # A company was given and several sources agree. An earlier job or one stray page isn't worth a question.
        say(f"{len(docs)} {'page names' if len(docs) == 1 else 'pages name'} somebody called {p['name']}, and they look like {len(found)} {'person' if len(found) == 1 else 'different people'}")
        if others or not found or not p["company"]:
            if unplaced:
                say(f"{len(unplaced)} LinkedIn {'profile has' if len(unplaced) == 1 else 'profiles have'} this name but no employer")
            q = who.question(p, found, unplaced)
            run.update(status="question", headline=q["title"], question=q)
            finish(run, "person", q["title"], "ask")
            return
    if not case and p["name"] and config.HAS_SEARCH:
        await _linkedin(run, say)
    if not case and not p["website"]:
        p["website"] = await who.website(p["company"], say)
        run["site_found"] = bool(p["website"])
    if case:
        got = cases.identity_sources(case, say)
    else:
        if p["website"]:
            say(f"Starting from {names.site_of(p['website'])}, not from the name")
        got = await identity.gather(p, say, known=looked)
    team, people = got["team"], got["people"]
    if team:
        say(f"The team page shows {len(people)} people to a visitor")
    elif not case:
        say("No page that lists the team could be opened", "warn")

    if not p["name"]:
        picks = identity.suggest(people, seller_of(desk, run))
        if not picks and run["mode"] == "live" and config.HAS_SEARCH and seller_of(desk, run)["problems"]:
            say("No team page helps, so looking for who runs the work your product touches")
            try:
                picks = await closer.search(p["company"], p["website"], seller_of(desk, run))
            except apis.SearchDown as e:
                say(str(e), "warn")
        run.update(status="question", headline=f"Who at {p['company']}?", question={"kind": "pick", "title": f"Who at {p['company']}?", "text": ("You gave a company, not a person. These people run the work your product touches." if seller_of(desk, run)["problems"] else "You gave a company, not a person. These people lead it.") if picks else
                   "You gave a company, not a person, and its team page couldn't be read. Add a name and run it again.",
                   "options": [{"id": f"pick{i}", "label": x["name"], "detail": x["role"], "name": x["name"], "role": x["role"]} for i, x in enumerate(picks)] + [identity.drop()]})
        finish(run, "person", "Needs a name", "ask")
        return

    if not case:
        await research.confirm_dates(got["docs"], [names.name_parts(p["name"])[-1]], 6)
    docs = store(run, got["docs"], say, prefix="P")
    if team:
        run["team"] = {"url": team["url"], "people": people[:60], "date": team.get("shown") or today.isoformat()}
        run["home_code"] = [u for _, u in (team["links"] + (got["home"] or {"links": []})["links"]) if re.search(r"greenhouse\.io|lever\.co|ashbyhq\.com", u)][:5]
        if pages.only_in_code(team, p["name"]):
            say(f"{p['name']} is still in the page's code, but a visitor can't see them", "warn")
    claims = await identity.read(brain, p, docs, today, say)
    good = identity.separate(identity.proven(claims, docs, p["name"], p["company"], p["website"]), docs, p["website"], p["company"])
    say(f"{len(good)} {'source mentions' if len(good) == 1 else 'sources mention'} them by name. {sum(c['independent'] for c in good)} independent")
    d = identity.decide(p, team, people, good, got["last_seen"], today, got.get("profile"))
    if got.get("trouble") and d["verdict"] == "unclear" and not run["vouched"]:
        raise AIProblem(f"{got['trouble'][0]} So this check is incomplete, and it says nothing about {p['name']}. Try again later.")
    for c in d["claims"]:
        if c["private_reason"]:  # Neither the words, nor the headline, nor the link may give the reason away.
            c.update(quote="", title="", url="", publisher="A source")
    d["website"] = p["website"]
    run["person"] = d
    note(run, "Code", d["title"])
    li = run.get("linkedin") or {}
    lp, moved = li.get("profile"), li.get("moved")
    if lp and d["verdict"] in ("unclear", "confirmed"):
        left = any(c["status"] in ("left", "leaving", "died") for c in d["claims"])
        if moved and not run["vouched"]:
            d.update(verdict="conflict", title=f"{p['name']} seems to have moved to {moved['company']}", private=False,
                     text=f"They wrote on LinkedIn that they started there ({dates.parse(moved['date']).strftime('%B %Y')})." if moved["date"] else "They wrote on LinkedIn that they started there.",
                     options=[{"id": "follow", "label": f"Follow {p['name'].split()[0]} to {moved['company']}", "detail": moved["role"] or "Their new company", "name": p["name"], "role": moved["role"], "company": moved["company"]},
                              {"id": "vouch", "label": f"They still work at {p['company']}", "detail": "You know better than the post. The run is marked “confirmed by you”."}, identity.drop()])
        elif d["verdict"] == "unclear" and lp["here"] and not left:
            if d["sources"]:
                d.update(verdict="confirmed", title=f"{p['name']} works at {p['company']}", text=d["text"].rstrip(".") + ". Their LinkedIn headline, as the search engine shows it, agrees.")
                say("Their LinkedIn headline settles it", "good")
            else:
                d["text"] += f" Their LinkedIn headline does say it: “{lp['headline'][:140]}”. A headline has no date, so it isn't enough by itself."
        elif d["verdict"] == "unclear" and not lp["here"] and lp["company"]:
            d["text"] += f" Their LinkedIn headline says something else: “{lp['headline'][:140]}”."
            d["options"] = [{"id": "follow", "label": f"Follow {p['name'].split()[0]} to {lp['company']}", "detail": lp["role"] or "As their headline says", "name": p["name"], "role": lp["role"], "company": lp["company"]}, *d["options"]]
        if lp["here"] and not d["role"] and lp["role"]:
            d["role"] = lp["role"]
            d["functions"] = names.functions_of(d["role"])
    own = profile.says(p.get("note", ""))  # Their own LinkedIn profile, saved by the rep. It settles a missing source, but never a report that they left.
    if d["verdict"] == "unclear" and own and not any(c["status"] in ("left", "leaving", "died") for c in d["claims"]) and names.same_name(own["name"], p["name"]) and names.same_company(own["company"], p["company"]):
        d.update(verdict="confirmed", title=f"{p['name']} is {identity.a_an(own['role'])} at {p['company']}", text="Their own LinkedIn profile says so. You saved it and added it here.", role=d["role"] or own["role"])
        d["functions"] = names.functions_of(d["role"])
        say("The LinkedIn profile you added settles it")
    if run.get("stated") and d["verdict"] == "unclear" and not any(c["status"] in ("left", "leaving", "died") for c in d["claims"]):
        run["vouched"] = True  # The rep picked the profile and said where they work. Asking once more adds nothing, unless a source disagrees.
        say("No source contradicts what you said, so your word counts here", "good")
    if d["verdict"] == "confirmed" or run["vouched"]:
        if d["verdict"] != "confirmed":
            d.update(verdict="vouched", title=f"{p['name']}, confirmed by you")
        finish(run, "person", d["title"])
        run["next"] = "research"
        if run.get("only_person") and not run["vouched"]:
            run.update(status="found", headline=d["title"])
    else:
        state = "stopped" if d["verdict"] in ("conflict", "stop") else "ask"
        run.update(status="stopped" if d["verdict"] == "stop" else "question", headline=d["title"], question={"kind": d["verdict"], "title": d["title"], "text": d["text"], "options": d["options"] if d["verdict"] != "stop" else []})
        finish(run, "person", d["title"], state)


# 3 -----------------------------------------------------------------------------------------
async def _research(desk, run, say, brain):
    person, p, today, s = run["person"], run["prospect"], date.today(), seller_of(desk, run)
    if run.pop("only_note", False):
        n = sum(d["kind"] == "pasted" for d in run["docs"].values()) + 1
        say("Reading only what you pasted. The rest is already done")
        new = store(run, [{"kind": "pasted", "url": "", "title": "What you pasted", "text": p["note"], "publisher": "You", "date": dates.iso(dates.find(p["note"])), "date_from": "your text", "key": f"N{n}"}], say, prefix="N")
        found = await research.read(brain, person, new, s, today, run.setdefault("tools", []))
        run["found"] = found + run.get("found", [])
        finish(run, "research", f"{len(found)} possible hooks in what you pasted")
        run["next"] = "proof"
        return
    if brain.case:
        docs, jobs, board = cases.research_sources(brain.case, say)
    else:
        say("Searching interviews, podcasts, talks, video, X, Instagram, Facebook, news and the company's job board")
        if not config.HAS_SEARCH:
            say("No search key is set, so only podcasts, job boards and the company's site are searched", "warn")
        trouble: list[str] = []
        docs, jobs, board = await research.gather(person, p["website"], " ".join(run.get("home_code", [])), say, trouble)
        run["search_trouble"] = trouble
        say(f"Checking the dates of {len(docs)} results on the pages themselves")
        await research.confirm_dates(docs, [person["name"], person["company"]])
    if jobs:
        say(f"Their job board has {len(jobs)} open roles")
    posts = (run.get("linkedin") or {}).get("posts") or []
    if posts:
        say(f"{len(posts)} LinkedIn {'post' if len(posts) == 1 else 'posts'} found earlier {'is' if len(posts) == 1 else 'are'} read too")
        docs = docs + [dict(x) for x in posts]
    if p.get("note"):
        docs = [{"kind": "pasted", "url": "", "title": "What you pasted", "text": p["note"], "publisher": "You", "date": dates.iso(dates.find(p["note"])), "date_from": "your text"}] + docs
    earlier = social.sift([d for d in run["docs"].values() if d["kind"] not in ("jobs", "pasted") and not d.get("from_index")], p["name"], p["company"], p["website"]) + [d for d in run["docs"].values() if d["kind"] not in ("jobs", "pasted") and d.get("from_index")]
    run["docs"] = {}
    merged = research.merge([d for d in docs if d["kind"] == "pasted"] + earlier + [d for d in docs if d["kind"] != "pasted"])
    kept = store(run, merged, say, prefix="D")
    seen = (run.get("looked") or {}).get("seen")
    if seen is not None:
        run["looked"]["new"] = sum(bool(d["url"]) and d["url"] not in seen for d in kept.values())
        say(f"{run['looked']['new']} of {len(kept)} pages are new since the last look")
    late = None if run["vouched"] else identity.late_news(person, kept, p["website"], today)
    if late:
        say(f"One of these pages changes the answer: {late['title']}", "bad")
        for c in late["claims"]:
            if c["private_reason"]:
                c.update(quote="", title="", url="", publisher="A source")
        run["person"] = {**late, "website": p["website"], "listed": person["listed"], "team_url": person["team_url"]}
        stop = late["verdict"] == "stop"
        run.update(status="stopped" if stop else "question", headline=late["title"], question={"kind": late["verdict"], "title": late["title"], "text": late["text"], "options": [] if stop else late["options"]})
        run["steps"]["person"].update(state="stopped", result=late["title"])
        finish(run, "research", "Found out they're gone" if late["title"].endswith("left " + p["company"]) else "Found news about their departure" if not stop else "Stopped", "stopped")
        note(run, "Code", late["title"])
        return
    found = []
    ads, by_code = research.team_signal(jobs, person, s, board, today)
    if ads:
        kept |= store(run, ads, say, prefix="J")
        say(ads[0]["extra"].split(". ", 1)[1].rstrip(".") + " in their own team")
    if brain.can_read:
        say(f"Reading {len(kept)} documents")
        found = await research.read(brain, person, kept, s, today, run.setdefault("tools", []))
    elif by_code:
        found = [{**by_code, "doc": "J1", "extra": ads[0]["extra"], "by_code": True}]
    run["found"] = found
    kinds = {}
    for d in run["docs"].values():
        kinds[d["kind"]] = kinds.get(d["kind"], 0) + 1
    label = {"article": "web page", "podcast": "podcast", "filing": "filing", "post": "post of their own"}
    parts = [(f"{n} posts of their own" if k == "post" and n > 1 else f"{n} {label[k]}{'s' if n > 1 else ''}") if k in label else {"jobs": "the job board", "pasted": "your text"}[k] for k, n in kinds.items()]
    finish(run, "research", f"{len(found)} possible {'hook' if len(found) == 1 else 'hooks'}, from {', '.join(parts)}" if parts else "Nothing found")
    run["next"] = "proof"


# 4 -----------------------------------------------------------------------------------------
async def _proof(desk, run, say, brain):
    for d in run["docs"].values():
        d.setdefault("mentions", research.mentions(d, run["person"]))
    p, s, today = run["person"], seller_of(desk, run), date.today()
    gone = None if run.get("back") else situation.away(run["docs"], p["name"], p["company"], today, p.get("website", ""))
    if gone:
        first = p["name"].split()[0]
        title = f"{p['name']} seems to be away right now"
        run.update(status="question", headline=title, question={"kind": "away", "title": title, "text": "A recent source says they aren't at work at the moment. Why isn't repeated here, and no message should mention it. A message now would wait unread, or look careless.",
                   "options": [{"id": "hold", "label": "Hold it, and look again later", "detail": f"{first} goes on your watch list"}, {"id": "back", "label": "They're back at work", "detail": "You know better than the source. This is written into the run's history."}]})
        finish(run, "proof", "Away right now", "ask")
        note(run, "Code", title)
        return
    makes, uses = situation.rivals(run.get("tools", []), run["docs"], s, p["company"], p.get("website", ""), today) if s["one_line"] else (None, None)
    run["uses"] = uses
    if makes and not run.get("rival_ok"):
        title = f"{p['company']} seems to sell something like {s['company']}"
        run.update(status="question", headline=title, question={"kind": "rival", "title": title, "text": f"“{makes['quote']}” ({makes['title']}, {makes['when']}). A message would show a competitor how you sell.",
                   "options": [{"id": "go_on", "label": "They're no competitor, go on", "detail": "This is written into the run's history."}, identity.drop()]})
        finish(run, "proof", "May be a competitor", "ask")
        note(run, "Code", title)
        return
    run["changed"] = situation.deal(run["docs"], p["company"], p.get("website", ""), today)
    if run["changed"]:
        say(f"{p['company']} {run['changed']['what']} {run['changed']['when']}, so older company news no longer counts", "warn")
    if uses:
        say(f"They already use {uses['product']}, which does a similar job. The message won't pretend otherwise, and won't name it", "warn")
    hooks = research.judge(run["found"], run["docs"], run["person"], seller_of(desk, run), date.today())
    proof_gates = ("quote", "who", "era", "date", "age")
    for h in hooks:
        bad = next((g for g in h["gates"] if g["key"] in proof_gates and not g["ok"]), None)
        say(f"{h['headline']}: {bad['label'] if bad else 'word for word on the page, ' + h['when']}", "bad" if bad else "good")
    ok = sum(all(g["ok"] for g in h["gates"] if g["key"] in proof_gates) for h in hooks)
    run["hooks"] = hooks
    run["care"] = research.bad_news(hooks, run["docs"], run["person"], date.today())
    run["hooks"] = situation.before_the_deal(research.too_close(hooks, run["care"]), run["changed"])
    # The page texts have done their job. Only what's needed to show and re-check a quote is kept.
    for k, d in run["docs"].items():
        d["text"] = "\n…\n".join([around(h["quote"], d["text"], 700) for h in hooks if h["doc"] == k and h["quote"]][:4]) or d["text"][:400]
    for x in (run.get("linkedin") or {}).get("posts") or []:
        x["text"] = x["text"][:200]
    run["checked_at"] = time.time()
    finish(run, "proof", f"{ok} of {len(hooks)} proven" if hooks else "Nothing to prove")
    run["next"] = "hook"


def around_of(run: dict) -> dict:
    return {"uses": run.get("uses"), "changed": run.get("changed")}


def colleagues(desk: str, run: dict, days: int = 30) -> list[dict]:
    """Other people at the same company this desk is writing to. They sit near each other and compare notes."""
    p, out = run["prospect"], []
    if not p["company"]:
        return out
    for r in db.runs(desk, 400):
        q = r["prospect"]
        if r["id"] == run["id"] or r["mode"] != run["mode"] or r["status"] in ("rejected", "stopped", "failed") or not r.get("pick") or not q["name"] or names.same_name(q["name"], p["name"]) or time.time() - r["created"] > days * 86400:
            continue
        if names.same_company(q["company"], p["company"]):
            h = next((h for h in r["hooks"] if h["id"] == r["pick"]), None)
            if h and not any(names.same_name(o["name"], q["name"]) for o in out):
                out.append({"id": r["id"], "name": q["name"], "role": (r.get("person") or {}).get("role") or q["role"], "headline": h["headline"], "quote": h["quote"], "url": h["url"], "points": h["points"]["total"], "approved": bool(approved(r)), "created": r["created"]})
    return out


def near_by(desk: str, run: dict) -> None:
    """For somebody who runs the whole company, or when there's no reason to write: who is nearer to the problem?"""
    s, p = seller_of(desk, run), run["person"]
    if run["mode"] != "live" or not s["problems"] or run.get("closer", {}).get("looked"):
        return
    boss = "whole_company" in p["functions"]
    if boss or run["status"] == "held":
        run["closer"] = {"boss": boss, "looked": False, "people": closer.on_page((run.get("team") or {}).get("people") or [], s, p["name"])}


def same_reason(a: dict, b: dict) -> bool:
    return drafts._run(a["quote"], b["quote"]) >= 5 or bool(a["url"]) and a["url"] == b["url"] and drafts._run(a["headline"], b["headline"]) >= 2


# 5 -----------------------------------------------------------------------------------------
async def _hook(desk, run, say, brain):
    if run["mode"] == "live" and config.HAS_AI and not run.get("doubted"):
        try:
            await research.doubt(brain, run["hooks"], seller_of(desk, run))
            run["doubted"] = True
            run["hooks"].sort(key=research.order_of)
        except AIProblem:
            say("The second opinion on the step to your product didn't come through, so judge that yourself", "warn")
    best = [h for h in run["hooks"] if not h["failed"]]
    for h in run["hooks"][:8]:
        say(f"{h['points']['total']} points. {h['headline']}" + (f". {h['failed']['why']}" if h["failed"] else ""), "bad" if h["failed"] else "good")
    if not best and run.get("search_trouble") and not any(h["pasted"] for h in run["hooks"]):
        run["next"] = "research"  # A failed search is no verdict on the prospect, so trying again searches again.
        run["steps"]["research"].update(state="failed", result=run["search_trouble"][0])
        raise AIProblem(f"{run['search_trouble'][0]} So nobody can say whether there's a reason to write. Try again later.")
    if not best:
        only_bad = bool(run["care"]) and run["hooks"] and all(h["sensitive"] for h in run["hooks"])
        first = run["person"]["name"].split()[0]
        title = f"Not a good time to write to {first}" if only_bad else f"No good reason to write to {first} yet"
        why = "The only recent news is bad news. A message now would look like you're using it." if only_bad else (
            "Hooks were found, but none passed. A thin reason reads as an excuse to sell." if run["hooks"] else f"{len(run['docs'])} pages and posts were read, and none says anything that leads to what you sell." if len(run["docs"]) > 2 else "Nothing public was found about this person or their team.")
        run.update(status="held", headline=title, question={"kind": "held", "title": title, "text": why + " If you know something, paste it below and the process will judge it like any other source.", "options": [],
                   "again": dates.iso(date.fromordinal(date.today().toordinal() + WATCH_DAYS))})
        near_by(desk, run)
        run["watch"] = {"on": run["question"]["again"], "n": (run.get("looked") or {}).get("n", 0) + 1}
        finish(run, "hook", "Nothing gets written", "stopped")
        note(run, "Code", title)
        return
    others = colleagues(desk, run)
    used = lambda h: next((c for c in others if same_reason(h, c)), None)
    top = next((h for h in best if not used(h)), best[0])
    run["shared"] = None
    if top is not best[0]:
        who = used(best[0])["name"]
        say(f"{who} at the same company already gets “{best[0]['headline']}”, so the next best reason is used here", "warn")
        run["shared"] = {"name": who, "avoided": True, "headline": best[0]["headline"]}
    elif used(top):
        who = used(top)["name"]
        say(f"{who} at the same company gets the same reason, and no other reason passed", "warn")
        run["shared"] = {"name": who, "avoided": False, "headline": top["headline"]}
    near_by(desk, run)
    ch, why = channel_for(top["points"]["total"], top["kind"])
    run["advice"] = {"channel": ch, "why": why}
    run["pick"] = top["id"]
    if run["channel"] == "auto":
        run["channel"] = ch
    finish(run, "hook", f"{top['headline']} ({top['points']['total']} points)")
    note(run, "Code", f"Chose the hook “{top['headline']}”, {top['points']['total']} of 100 points")
    run["next"] = "draft"


# 6 -----------------------------------------------------------------------------------------
async def _draft(desk, run, say, brain):
    ch, s = run["channel"], seller_of(desk, run)
    hook = hook_for(run, ch)
    if not hook:
        run["channel"] = run["drafts"] and next(iter(run["drafts"])) or "email"
        finish(run, "draft", "A follow-up needs a second good hook, and there is only one", "ask")
        run.update(status="ready" if run["drafts"] else "held", headline="No second hook for a follow-up", next=None)
        run["notice"] = "A follow-up has to bring something new. This prospect has only one hook that passed, so none was written."
        return
    run["notice"] = None
    if ch != "followup" and not run["drafts"] and not run.get("picked"):  # Two colleagues on one list can choose at the same moment. The one who came later gives way.
        clash = next((c for c in colleagues(desk, run) if (c["created"], c["id"]) < (run["created"], run["id"]) and same_reason(hook, c)), None)
        other = clash and next((h for h in run["hooks"] if not h["failed"] and h["id"] != hook["id"] and not any(same_reason(h, c) for c in colleagues(desk, run))), None)
        if other:
            say(f"{clash['name']} at the same company gets the same reason, so the next best one is used here", "warn")
            run.update(pick=other["id"], shared={"name": clash["name"], "avoided": True, "headline": hook["headline"]})
            hook = other
        elif clash:
            run["shared"] = {"name": clash["name"], "avoided": False, "headline": hook["headline"]}
    say(f"Writing a {drafts.CHANNELS[ch]['label'].lower() if ch != 'li_note' and ch != 'li_message' else drafts.CHANNELS[ch]['label']} on one hook")
    change = run.pop("change", "")
    d = await draft.write(brain, ch, run["person"], hook, s, run["care"], change=change, before=run["drafts"].get(ch), say=say, around=around_of(run))
    misses = lambda x: any(c["key"] == "cold_fit" and not c["ok"] for c in x["checks"])
    if misses(d) and ch != "followup" and not run["drafts"] and not run.get("picked"):  # A true reason that doesn't lead to what's sold. Another one may.
        other = next((h for h in run["hooks"] if not h["failed"] and h["id"] != hook["id"] and not any(same_reason(h, c) for c in colleagues(desk, run))), None)
        if other:
            say(f"“{hook['headline']}” doesn't lead to what you sell after all. Trying “{other['headline']}”", "warn")
            second = await draft.write(brain, ch, run["person"], other, s, run["care"], change=change, say=say, around=around_of(run))
            if not misses(second) and not drafts.blocking(second["checks"]):
                run["pick"], d = other["id"], second
                note(run, "AI", f"Used “{other['headline']}”, because “{hook['headline']}” didn't lead to what you sell")
    run["drafts"][ch] = d
    used = next((h for h in run["hooks"] if h["id"] == run["pick"]), None)
    if used and ch != "followup":  # The list of steps names the reason that's really in the message.
        run["steps"]["hook"]["result"] = f"{used['headline']} ({used['points']['total']} points)"
    bad = [c for c in d["checks"] if not c["ok"]]
    finish(run, "draft", f"{len(d['checks']) - len(bad)} of {len(d['checks'])} checks passed" + ((", after one rewrite" if d["rewrites"] == 1 else f", after {d['rewrites']} rewrites") if d["rewrites"] else ""))
    note(run, "AI", f"Wrote the {drafts.CHANNELS[ch]['label']}")
    run["next"] = "review"


# 7 -----------------------------------------------------------------------------------------
async def _review(desk, run, say, brain):
    run.update(status="ready", next=None, headline=f"Ready for your review: {drafts.CHANNELS[run['channel']]['label']}")
    finish(run, "review", "Waiting for you", "ask")


def stale(run: dict) -> bool:
    """A live check that is a week old. People change jobs, and news breaks."""
    return run["mode"] == "live" and run["status"] == "ready" and time.time() - run.get("checked_at", run["created"]) > FRESH_DAYS * 86400


RUN = {"records": _records, "person": _person, "research": _research, "proof": _proof, "hook": _hook, "draft": _draft, "review": _review}


def seller_of(desk: str, run: dict | None = None) -> dict:
    """A run keeps the seller it started with, so a later change can't mix two products in one message."""
    return (run or {}).get("seller") or seller.chosen(db.seller(desk)) or seller.ready("loopback")


def approved(run: dict) -> list[str]:
    """The messages of this run that were approved. Each one is approved on its own."""
    return [k for k, d in run["drafts"].items() if d.get("approved_at")] or ([run["channel"]] if run["status"] == "approved" and run["drafts"] else [])


def hook_for(run: dict, channel: str) -> dict | None:
    good = [h for h in run["hooks"] if not h["failed"]]
    if channel == "followup":
        first = next((h for h in good if h["id"] == run["pick"]), None)
        fresh = lambda h: h["id"] != run["pick"] and not (first and h["doc"] == first["doc"] and drafts._run(h["quote"], first["quote"]) >= 5)  # The same fact twice isn't new.
        return next((h for h in good if fresh(h)), None)
    return next((h for h in good if h["id"] == run["pick"]), None)


def store(run: dict, docs: list[dict], say, prefix: str) -> dict[str, dict]:
    out, n = {}, 0
    for d in docs:
        n += 1
        k = d.get("key") or f"{prefix}{n}"
        body, orders = without_steering(d["text"])
        if orders:
            say(f"A page tried to give the AI orders: “{orders[0][:90]}”. Those words were removed", "warn")
            run.setdefault("orders", []).append({"doc": k, "text": orders[0]})
        out[k] = {**d, "text": body[:24000]}
    run["docs"].update(out)
    return out


def resume_all() -> None:
    """After a restart, whatever was still working starts that step again."""
    if config.HELD:
        return  # Another server may still be on them. The browser picks them up.
    for desk, run in db.unfinished():
        start(desk, run)

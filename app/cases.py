"""The saved examples. Their web pages were stored, so a demo never depends on somebody else's website.
Everything the process does with them is the same code that runs for a prospect you type in."""
import copy
import json
from datetime import date

from . import config
from .rules import dates, names
from .sources import page as pages

CASES = {c["id"]: c for c in json.loads((config.ROOT / "cases" / "cases.json").read_text())}
CONTACTS = [{"name": "Tara Lindqvist", "company": "Fernway Hotels", "status": "do_not_contact", "note": "Replied “please take me off your list” to a colleague.", "owner": ""}]


def get(cid: str) -> dict | None:
    return CASES.get(cid)


def listed() -> list[dict]:
    return [{k: c.get(k) for k in ("id", "situation", "expect", "made_up", "prospect", "saved_on", "seller")} for c in sorted(CASES.values(), key=lambda c: c["order"])]


def for_seller(name: str, company: str, sid: str) -> dict | None:
    """The saved example for this person, written for this seller if there is one."""
    same = [c for c in CASES.values() if names.same_name(c["prospect"]["name"], name) and names.same_company(c["prospect"]["company"], company)]
    return next((c for c in same if c.get("seller", "loopback") == sid), same[0] if same else None)


def _dated(items: list[dict]) -> list[dict]:
    out = []
    for d in copy.deepcopy(items):
        if "days_ago" in d:
            d["date"] = dates.ago(d.pop("days_ago"), date.today())
        d.setdefault("date", None)
        out.append(d)
    return out


def identity_sources(case: dict, say) -> dict:
    say("Using the saved pages" + (f" from {case['saved_on']}" if case.get("saved_on") else " of a made-up company"))
    t, team = case.get("team"), None
    if t:
        html = t.get("html") or (config.ROOT / "cases" / t["file"]).read_text()
        team = pages.read(html, t["url"])
        team["shown"] = t.get("shown")
    if case.get("last_seen"):
        say(f"An archived copy of the team page showed them on {dates.parse(case['last_seen']['date']).strftime('%-d %B %Y')}")
    return {"team": team, "home": None, "people": pages.roster(team) if team else [], "docs": _dated(case["identity_docs"]), "last_seen": case.get("last_seen")}


def research_sources(case: dict, say) -> tuple[list[dict], list[dict], str]:
    say("Using the saved interviews, podcasts, news and job ads")
    return _dated(case["docs"]), _dated(case.get("jobs", [])), case.get("board", "")


def fill(answer, run: dict):
    """A saved draft says HOOK where the id of the chosen hook belongs."""
    from .engine import hook_for
    hook = hook_for(run, run["channel"]) if run.get("hooks") else None

    def swap(x):
        if isinstance(x, dict):
            return {k: swap(v) for k, v in x.items()}
        if isinstance(x, list):
            return [swap(v) for v in x]
        return hook["id"] if x == "HOOK" and hook else x
    return swap(answer)


def people(case: dict) -> list[dict]:
    """Saved search results for a name that several people share."""
    return _dated(case.get("people", []))

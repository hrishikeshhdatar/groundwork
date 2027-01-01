"""Step 1. May we write to this person at all? It costs nothing, so it comes before any research."""
import time

from ..rules import names

STATUS = {"do_not_contact": "Asked not to be contacted", "customer": "Already a customer", "in_talks": "A colleague is already in touch"}


def check(prospect: dict, contacts: list[dict], seller: dict) -> dict | None:
    """Returns what stands in the way, or None."""
    if names.same_company(prospect["company"], seller["company"]):
        return {"kind": "own_company", "title": f"{prospect['name']} works at your own company", "text": "There is nobody to win over here.", "can_go_on": False}
    rival = next((r for r in seller.get("rivals", []) if names.same_company(r, prospect["company"])), None)
    if rival:
        return {"kind": "rival", "title": f"{prospect['company']} sells something like {seller['company']}", "text": "It's on your list of rivals. A message would show a competitor how you sell.", "can_go_on": True}
    for c in contacts:
        person = bool(c.get("name")) and names.same_name(c["name"], prospect["name"])
        company = bool(c.get("company")) and names.same_company(c["company"], prospect["company"])
        note = f" Note: {c['note']}" if c.get("note") else ""
        if c["status"] == "do_not_contact":
            if person and (company or not c.get("company")):
                return {"kind": "do_not_contact", "title": f"{prospect['name']} asked not to be contacted", "text": f"That holds for every rep and every channel. Nothing was looked up.{note}", "can_go_on": False}
            if person:
                return {"kind": "maybe_opted_out", "title": f"A {prospect['name']} asked not to be contacted",
                        "text": f"They were at {c['company']} then. A no still counts after a job change, so check that this is somebody else.{note}", "can_go_on": True}
            if company and not c.get("name"):
                return {"kind": "do_not_contact", "title": f"{prospect['company']} asked not to be contacted", "text": f"The whole company is on the list.{note}", "can_go_on": False}
        elif person and company or (company and not c.get("name")):
            who = f" by {c['owner']}" if c.get("owner") else ""
            title = f"{c.get('name') or prospect['company']} is already a customer" if c["status"] == "customer" else f"A colleague is already talking to {c.get('name') or prospect['company']}"
            return {"kind": c["status"], "title": title, "text": f"A cold message would look careless. The account is looked after{who or ' by someone else'}.{note}", "can_go_on": True}
    return None


def recent(run: dict, runs: list[dict], days: int) -> dict | None:
    """Has this desk already approved a message to the same person, or is one waiting?"""
    p = run["prospect"]
    for r in runs:
        q, age = r["prospect"], (time.time() - r.get("approved_at", r["created"])) / 86400
        if r["id"] == run["id"] or r["mode"] != "live" or (r["status"] not in ("approved", "ready") and not any(d.get("approved_at") for d in r["drafts"].values())) or age > days:
            continue
        if q.get("name") and names.same_name(q["name"], p["name"]) and names.same_company(q["company"], p["company"]):
            when = "today" if age < 1 else ("yesterday" if age < 2 else f"{int(age)} days ago")
            if r["status"] == "approved" or any(d.get("approved_at") for d in r["drafts"].values()):
                return {"kind": "already_written", "title": f"A message to {p['name']} was approved {when}", "text": "A second first message would show that nobody is keeping track. For a reminder, open that run and choose Follow-up.", "can_go_on": True}
            return {"kind": "already_written", "title": f"A draft for {p['name']} is already waiting for you", "text": f"It was made {when}. Open it from the dashboard instead of starting again.", "can_go_on": True}
    return None

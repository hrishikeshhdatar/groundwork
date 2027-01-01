"""What is going on around the prospect right now, and what it does to a message.

Somebody on leave, a company that was just bought, a rival product in use, a source in another language.
Each of these leaves the facts true and can still make the message wrong.
"""
import re
from datetime import date

from . import dates, names, text

_ON_LEAVE = re.compile(
    r"\b(?:(?:is|am|'s|'m|be|been|currently|now|while|went|goes|going|stays|remains) (?:\w+ )?on (?:(?:extended|maternity|paternity|parental|medical|sick|family|personal|annual|study|unpaid|temporary) )*(?:leave|sabbatical)"
    r"|(?:taking|takes|begins|starts|started|begun) (?:an? |his |her |their )?(?:\w+ )?(?:leave of absence|sabbatical|(?:maternity|paternity|parental|medical|extended) leave)|on sabbatical|stepp(?:ed|ing) (?:back|away) (?:\w+ ){0,3}for (?:\w+ ){1,2}(?:weeks|months)|out of (?:the )?office until|during (?:his|her|their) (?:\w+ )?(?:leave|sabbatical))\b", re.I)
_BACK = re.compile(r"\b(?:return(?:s|ed|ing)?|back|came back) from (?:\w+ ){0,4}(?:leave|sabbatical)\b", re.I)


def away(docs: dict[str, dict], person: str, company: str, today: date, website: str = "") -> dict | None:
    """A recent page says they aren't at work for now. Why they're away is never kept or shown."""
    last = text.fold(names.name_parts(person)[-1]).lower() if names.name_parts(person) else ""
    gone = back = None
    for d in docs.values():
        pasted, days = d["kind"] == "pasted", dates.age(d["date"], today)
        if not last or not pasted and (days is None or days > 180) or not pasted and d["kind"] != "post" and (not names.names_person(f"{d['title']} {d['text']}", person) or not names.names_company(f"{d['title']} {d['text']}", company, website)):
            continue
        when = d["date"] or today.isoformat()
        for s in text.sentences(d["text"]):
            low = text.fold(s)
            post = d["kind"] == "post" and bool(re.search(r"\bi(?:'m| am)?\s*$", low[:m.start()] if (m := _ON_LEAVE.search(low)) else "", re.I))
            if last not in low.lower() and not pasted and not post:
                continue
            m = _ON_LEAVE.search(low)
            if _BACK.search(low):
                back = max(back or "", when)
            elif m and (pasted or post or last in low[:m.start()].lower()[-90:]):  # The person has to come right before it. “Park explained the parental leave policy” is about something else.
                gone = max(gone or "", when)
    return {"when": gone} if gone and (not back or back < gone) else None


_TALK = re.compile(r"\b(?:could|may|might|in talks|talks|consider\w*|explor\w*|rumou?r\w*|reportedly|bid for|offers? to|reject\w*|fails?|failed|abandon\w*|calls? off|blocked|stake|shares in|why)\b", re.I)


def deal(docs: dict[str, dict], company: str, website: str, today: date) -> dict | None:
    """The company itself was bought or merged in the last year. Only headlines count, and only if the company is the one that changes hands."""
    key = next((w for w in text.words(company) if len(w) > 2), "")
    if not key:
        return None
    c = re.escape(key) + r"\b(?!'s)(?:[ ,]+(?:inc|ltd|llc|gmbh|ag|plc|limited|group)\b\.?)?"
    bought = re.compile(rf"\b{c},? (?:is |was |has been |to be |will be |gets |agrees to be |being )*(?:acquired|bought|purchased|taken over|taken private|sold)\b(?= (?:by|to)\b)"
                        rf"|\b{c} (?:is |becomes |now )*(?:part of|a unit of)\b|\b(?:acquires?|acquired|acquiring|to acquire|buys?|bought|takes over|snaps up|snapped up|swallows|(?:acquisition|takeover|purchase|buyout) of) (?:\w+ ){{0,3}}{c}(?! (?:customers?|unit|division|arm|stores?|assets|office))", re.I)
    merged = re.compile(rf"\b{c} joins (?:\w+ ){{1,3}}in merger\b|\b{c}(?: and (?:\S+ ){{1,3}}|,? )(?:to |will |have |has |is |are |agree to |complete )*(?:merge[sd]?|merging|merger)\b|\b(?:merges?|merged|merger|merging) (?:\w+ ){{0,3}}(?:with|of|between|and) (?:\w+ ){{0,3}}{c}", re.I)
    found = []
    for k, d in docs.items():
        days, t = dates.age(d["date"], today), text.norm(d["title"])
        if d["kind"] != "article" or days is None or not 0 <= days <= 365 or _TALK.search(t) or not names.names_company(d["title"], company, website):
            continue
        what = "was bought" if bought.search(t) else "merged" if merged.search(t) else None
        if what:
            found.append({"what": what, "doc": k, "title": d["title"], "url": d["url"], "date": d["date"], "when": dates.in_words(d["date"], today)})
    return max(found, key=lambda f: f["date"]) if found else None


def before_the_deal(hooks: list[dict], change: dict | None) -> list[dict]:
    """Company and team news from before the sale describes a company that no longer exists in that form. What the person said themselves still stands."""
    for h in hooks:
        if change and not h["failed"] and h["kind"] in ("their_company", "their_team") and not h["pasted"] and h["date"] and h["date"] < change["date"]:
            why = f"From before the company {change['what']}. Plans and teams change after that"
            h["failed"] = {"gate": "era", "why": why}
            for g in h["gates"]:
                if g["key"] == "era":
                    g.update(ok=False, label=why)
    return sorted(hooks, key=lambda h: (h["failed"] is not None, -h["points"]["total"], h["level"]))


def rivals(claims: list[dict], docs: dict[str, dict], seller: dict, company: str, website: str, today: date) -> tuple[dict | None, dict | None]:
    """Does the company make something like ours, or use something like ours? The AI or the rep's own list names it. Code wants the words on the page, recent, and about this company."""
    makes = uses = None
    known = [r for r in seller.get("rivals", []) if not names.same_company(r, company)]
    for k, d in docs.items():
        for s in text.sentences(d["text"]):
            for r in known:
                if re.search(rf"(?<![\w-]){re.escape(r)}(?![\w-])", s) and (names.names_company(s, company, website) or d["kind"] == "jobs" or re.search(r"\b(?:we|our)\b", s, re.I)) and re.search(r"\b(?:us(?:e|es|ed|ing)|with|runs? on|switched to|implement\w*|roll\w* out|experience|chose|customer)\b", s, re.I):
                    claims = [*claims, {"doc": k, "quote": " ".join(s.split()[:40]), "product": r, "relation": "uses"}]
    for c in claims:
        d = docs.get(c["doc"])
        days = dates.age(d["date"], today) if d else None
        if not d or not c["product"] or days is None or days > 540 or not text.on_page(c["quote"], d["text"]) or names.same_company(c["product"], seller["company"]):
            continue
        if not (d["kind"] in ("jobs", "pasted") or names.names_company(f"{d['title']} {d['text']}", company, website)):
            continue
        named = text.squash(c["product"]) in text.squash(c["quote"])
        row = {"product": c["product"], "quote": c["quote"], "url": d["url"], "title": d["title"], "when": dates.in_words(d["date"], today) if d["date"] else "pasted by you"}
        if c["relation"] == "makes" and (named or names.names_company(c["quote"], company, website)):
            makes = makes or row
        elif c["relation"] == "uses" and named and not names.same_company(c["product"], company):
            uses = uses or row
    return makes, uses


# Language ------------------------------------------------------------------------------------

_ENGLISH = set("the of and to in a is that for it with as was on are be this by have from or had not but what all were when we there can an your which their if do will each how them then she he they you i my our has who its about into more no out so up at us because just than been".split())


def english(s: str) -> bool:
    w = text.words(s)
    latin = sum(c.isascii() for c in s if c.isalpha()) / max(1, sum(c.isalpha() for c in s))
    return latin > .6 and (len(w) < 5 or sum(x in _ENGLISH for x in w) / len(w) >= .12)


def foreign(quote: str, page: str) -> bool:
    """Both the quote and the page around it, so one English headline without a “the” isn't taken for German."""
    return not english(quote) and not english(page[:3000])

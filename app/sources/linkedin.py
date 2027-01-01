"""What a search engine publicly shows of LinkedIn. The app never opens LinkedIn, never signs in, and never gets past a login.

Two searches per person: one for the profile, one for posts. From a profile only the headline and the job of today are kept.
Posts count as the person's own words only if the address says who wrote them, and their date is read from the number in the address.
"""
import asyncio
import re
from datetime import date, datetime, timezone

from ..rules import dates, names, text
from . import apis

_IN = re.compile(r"linkedin\.com/in/([\w%.-]+)", re.I)
_POST = re.compile(r"linkedin\.com/posts/([\w%.-]+?)_", re.I)
_PULSE = re.compile(r"linkedin\.com/pulse/([\w%-]+)", re.I)
_ID = re.compile(r"(?:activity|ugcPost|share)[-:](\d{18,20})", re.I)
_COMMENTS = re.compile(r"\n\s*(?:\d[\d,.]* (?:Comments?|Reactions?)\b|Like Comment|Like\s*\n\s*Comment|To view or add a comment|Report this comment|More Relevant Posts|See more comments|More from this author|Others also viewed|Explore topics)|\bTo view or add a comment, sign in\b|\bMore Relevant Posts\b", re.I)
_PAST = r"(?:former(?:ly)?|ex|previous(?:ly)?|past|prior)"
_NOW_JOB = re.compile(r"(?:^|\n)[#*\s]*([^\n]{3,90}?) at ([^\n(]{2,70}?)(?:\s*\([^\n]*\))?[*\s]*\n+\s*(?:Dates?:\s*)?(?:[A-Z][a-z]+ )?\d{4}\s*[-–—]\s*Present", re.I)
_MOVED = re.compile(r"\b(?:start(?:ing|ed)|began|beginning|accepted|taken on) (?:a |my )new (?:position|role|job|chapter)(?: as (?:an? |the )?(?P<r1>[^.!\n]{3,80}?))? (?:at|with) (?P<c1>[A-Z][^.!,\n]{1,60}?)(?=[.!,\n]|$)"
                    r"|\bI(?:'ve|'m| have| am)? (?:just |now |officially )*(?:joined|joining) (?P<c2>[A-Z][^.!,\n]{1,60}?) as (?:an? |the |their )?(?P<r2>[^.!,\n]{3,80})")
_REPOST = re.compile(r"\breposted this\b", re.I)


_PLACE = re.compile(r"\s(?:(?:San|New|Los|Las|Santa|St\.?|Greater|Navi|Cape|Hong|Tel|Kuala|Abu|Buenos|Mexico|Salt Lake) )?[A-Z][\w.'-]+(?:, [A-Z][\w.' -]+)+, [A-Z]{2}$")


_WALL = re.compile(r"^(?:[^\n]{0,60}\n)?\W*(?:Agree & Join LinkedIn|LinkedIn respects your privacy|Sign in to view more content|Join now to view|Sign in\b|New to LinkedIn|LinkedIn is better on the app)", re.I)
_WALL_LINE = re.compile(r"Agree & Join LinkedIn|By clicking Continue|User Agreement|Cookie Policy|Privacy Policy|respects your privacy|essential and non-essential cookies|Sign in\b|Create your free account|Join now|New to LinkedIn|Email or phone|Forgot password|Skip to main content|better on the app|Don.t have the app|Microsoft Store|Open the app|^\W*(?:or|Password|Show|Accept|Reject|Continue)\W*$", re.I)


def past_the_wall(body: str) -> str:
    """Some copies begin with LinkedIn's own sign-in box. Nobody wrote that."""
    if not _WALL.search(body[:400]):
        return body
    lines = body.splitlines()
    last = max((i for i, x in enumerate(lines[:25]) if _WALL_LINE.search(x) and len(x) < 400), default=-1)
    return "\n".join(lines[last + 1:])


def tidy_post(body: str) -> str:
    """Only what the author wrote: no page header, no other people's posts below it, no formatting marks."""
    at = re.search(r"\bReport this post\b", body[:900])
    if at:
        body = body[at.end():]
    body = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", body)
    body = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", body)
    body = re.sub(r"^\W*(?:[^\n]{2,60}[’']s Post\b)?\W*(?:View (?:organization page|profile) for [^\n]*)?", "", body.strip())
    body = re.split(r"\bView (?:organization page|profile) for\b", body, maxsplit=1)[0]  # Below this comes somebody else's post that was shared.
    return re.sub(r"[ \t]+", " ", re.sub(r"\s*\\+\s*", "\n", body)).strip()


def slug_of(s: str) -> str:
    m = _IN.search(s or "")
    return m[1].lower().rstrip(".") if m else ""


def _letters(s: str) -> str:
    return re.sub(r"[^a-z]", "", text.fold(s).lower())


def written_on(url: str) -> str | None:
    """LinkedIn numbers its posts by time, so the number in the address says when it was written."""
    m = _ID.search(url)
    if not m:
        return None
    day = datetime.fromtimestamp((int(m[1]) >> 22) / 1000, timezone.utc).date()
    return day.isoformat() if date(2012, 1, 1) <= day <= date.today() else None


def _named(shown: str, person: str) -> str:
    """full, short (“Declan I.”) or nothing."""
    shown = re.sub(r"\s*[|(,].*$", "", shown).strip()
    if names.same_name(shown.title() if shown.isupper() else shown, person):
        return "full"
    a, b = shown.split(), names.name_parts(person)
    return "short" if len(a) == 2 and len(b) >= 2 and re.fullmatch(r"\w\.?", a[1]) and _letters(a[0]) == _letters(b[0]) and _letters(a[1]) == _letters(b[-1])[:1] else ""


def _works_at(line: str, company: str, site: str) -> bool:
    """The company stands there as today's, not as “formerly Acme”."""
    now = re.sub(rf"\(?\b{_PAST}\b[- ]?[^|•·)\n]{{0,80}}\)?", " ", line, flags=re.I)
    return names.names_company(now, company, site)


def read_profile(d: dict, person: str, company: str, site: str = "") -> dict | None:
    """The headline and the current job from one search result, or None if it's another person."""
    slug = slug_of(d["url"])
    title = re.sub(r"\s*[|–-]\s*(?:Professional Profile\s*\|\s*)?LinkedIn.*$", "", d["title"], flags=re.I).strip()
    shown, _, rest = title.partition(" - ")
    how = _named(shown, person)
    if not slug or not how:
        return None
    body = "\n".join(x.strip() for x in d["text"][:9000].splitlines() if x.strip())
    jobs = [(a.strip(" #*"), b.strip()) for a, b in _NOW_JOB.findall(body)][:2]
    head = re.split(r"(?:^|\n|\s)#*\s*(?:Profile Location|Location:|About\b|Experience\b|Activity\b|\d[\d,+]* (?:connections|followers))", body, maxsplit=1)[0]
    head = re.sub(r"^[#*\s]*" + re.escape(shown) + r"[\s#*|:,-]*", "", head.strip(), flags=re.I)
    head = re.sub(r"\s+", " ", head).strip(" #*-")
    headline = rest.strip() if " at " in rest and not (4 < len(head) <= 260 and len(head) > len(rest)) else (head if 4 < len(head) <= 260 else "") or rest.strip()
    label = lambda k: next((m[1].strip(" #*|-") for m in [re.search(rf"\b{k}:\s*(.+?)(?=\s*\b(?:Headline|Current role|Current company|Company|Location|Connections|Followers|Summary|About|Experience|Education|Skills):|\n|$)", body[:1500])] if m), "")
    if label("Headline"):  # Some copies come with labels.
        headline = label("Headline")
        if not jobs and label("Current role") and label("Current company"):
            jobs = [(label("Current role"), label("Current company"))]
    headline = _PLACE.sub("", " " + headline).strip()
    role, at = jobs[0] if jobs else ("", "")
    if not jobs:
        m = re.search(r"^(.{3,80}?) (?:at|@) ([^|•·,(]{2,60})", headline)
        role, at = (m[1].strip(), m[2].strip()) if m else ("", "")
    here = bool(company) and (_works_at(headline, company, site) or any(_works_at(f"{a} at {b}", company, site) for a, b in jobs))
    if how == "short" and not (here or company and names.names_company(f"{headline} {body[:3000]}", company, site)):
        return None  # “Jo P.” could be anybody.
    return {"url": f"https://www.linkedin.com/in/{slug}", "slug": slug, "name": shown, "headline": headline[:260], "role": role[:100], "company": company if here else at[:70], "here": here,
            "knows_company": here or bool(company) and names.names_company(body, company, site)}


def read_post(d: dict, person: str, company: str, site: str, profile: dict | None) -> dict | None:
    """A post or article that this person wrote. Words of people who comment are cut off."""
    url, by = d["url"].split("?")[0], ""
    m = _POST.search(url)
    if m:
        by = m[1].lower()
    first, last = (_letters(names.name_parts(person)[0]), _letters(names.name_parts(person)[-1])) if len(names.name_parts(person)) > 1 else ("", "")
    fits = lambda s: bool(first) and first in _letters(s) and last in _letters(s)
    if profile and by:
        mine = by == profile["slug"]
    elif by:
        mine = fits(by)
    elif _PULSE.search(url):
        mine = fits(_PULSE.search(url)[1]) or bool(re.search(rf"\b(?:by|author)\b[:\s]+{re.escape(person)}\b", d["text"][:600], re.I))
    else:
        return None
    d = {**d, "text": "\n".join(x.strip() for x in d["text"][:20000].splitlines() if x.strip())}  # Thousands of empty lines would keep the patterns below busy for seconds.
    shared = _REPOST.search(d["text"][:300])
    body = tidy_post(_COMMENTS.split(past_the_wall(d["text"]), maxsplit=1)[0].strip())[:3000]
    company_post = bool(by) and not mine and _letters(by).startswith(_letters(names.company_key(company))) and len(_letters(names.company_key(company))) > 3
    if not (mine or company_post) or len(body) < 40 or shared or _WALL.search(body[:400]):
        return None
    if mine and not (profile and profile["knows_company"] or names.names_company(f"{d['title']} {body}", company, site)):
        return None  # Right name, but nothing ties it to this company. It could be a namesake.
    who = person if mine else company
    flat = re.sub(r"\s+", " ", body)
    flat = flat if len(flat) < 90 else flat[:90].rsplit(" ", 1)[0] + "…"
    return apis.doc("post" if mine else "article", url, f"{who} on LinkedIn: {flat}", body, publisher="LinkedIn", day=written_on(url) or d["date"], date_from="the post's number" if written_on(url) else "search engine",
                    from_index=True, **({"mentions": {"person": True, "company": True}} if mine else {}))


async def look(person: str, company: str, role: str = "", site: str = "", slug: str = "") -> dict:
    """{"profile", "posts", "others", "moved"}. Raises SearchDown only if both searches fail."""
    asks = [f"{person} {company or role} LinkedIn profile".replace("  ", " ") + (f" linkedin.com/in/{slug}" if slug else ""), f"{person} {company} LinkedIn post".replace("  ", " ")]
    done = await asyncio.gather(*(apis.search(q, domains=["linkedin.com"], n=10, deep=True) for q in asks), return_exceptions=True)
    if all(isinstance(r, Exception) for r in done):
        raise next((r for r in done if isinstance(r, apis.SearchDown)), done[0])
    found = {d["url"].split("?")[0]: d for r in done if not isinstance(r, Exception) for d in r if "linkedin.com" in names.site_of(d["url"])}
    people: dict[str, dict] = {}
    for d in found.values():
        p = read_profile(d, person, company, site)
        if p and (p["slug"] not in people or len(p["headline"]) > len(people[p["slug"]]["headline"])):
            people[p["slug"]] = p
    sure = [p for p in people.values() if p["slug"] == slug] or [p for p in people.values() if p["here"]] or [p for p in people.values() if p["knows_company"]]
    profile = sure[0] if sure and (len(sure) == 1 or slug or sure[0]["here"]) else None
    posts = [x for d in found.values() for x in [read_post(d, person, company, site, profile)] if x]
    posts.sort(key=lambda d: d["date"] or "", reverse=True)
    moved = None
    for d in posts:
        m = _MOVED.search(d["text"]) if d["kind"] == "post" and (dates.age(d["date"], date.today()) or 9999) <= 365 else None
        to = m and (m["c1"] or m["c2"]).strip()
        if to and not names.same_company(to, company) and not names.names_company(to, company, site):
            moved = {"role": (m["r1"] or m["r2"] or "").strip(), "company": to, "date": d["date"], "url": d["url"]}
            break
    return {"profile": profile, "posts": posts[:8], "others": len([p for p in people.values() if p is not profile]), "moved": moved, "people": list(people.values())[:8]}

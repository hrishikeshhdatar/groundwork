"""X, Instagram and Facebook, as far as a search engine publicly shows them. The app never opens them and never signs in.

On X, a post by the person counts if it names their company: many people write about their work there.
On Instagram and Facebook only the company's own posts count, and posts by others that name both the person and the company.
Somebody's own account there is private life, even when it's public, and a stranger who quotes it is creepy.
"""
import re
from datetime import date, datetime, timezone

from ..rules import dates, names, text
from . import apis

SITES = {"x.com": "X", "twitter.com": "X", "instagram.com": "Instagram", "facebook.com": "Facebook"}
_X = re.compile(r"(?:x|twitter)\.com/(\w{1,15})/status/(\d{8,20})", re.I)
_INSTA = re.compile(r"instagram\.com/(?:([\w.]{1,30})/)?(?:p|reel|tv)/([\w-]{6,14})", re.I)
_FACE = re.compile(r"facebook\.com/(?:([\w.-]+)/(?:posts|videos|photos)/|(?:permalink|story)\.php|watch|reel/|share/p/)", re.I)
_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
_WALL = re.compile(r"^\W*(?:log in|sign up|see posts, photos|don.t miss what|javascript is (?:not available|disabled)|you must log in|this content isn.t available|create an account)", re.I)
_BELOW = re.compile(r"\n\s*(?:\d[\d,.]*[KM]? (?:comments?|replies|likes|reposts)\b|view all \d+ comments|most relevant|relevant people|log in to|new to x\?|more posts from|related (?:posts|pages))", re.I)


def site(url: str) -> str:
    return SITES.get(names.site_of(url), "")


def _letters(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.fold(s or "").lower())


def _day(ms: int) -> str | None:
    try:
        day = datetime.fromtimestamp(ms / 1000, timezone.utc).date()
    except (OverflowError, ValueError, OSError):
        return None
    return day.isoformat() if date(2010, 11, 1) <= day <= date.today() else None


def written_on(url: str) -> str | None:
    """X and Instagram number their posts by time, so the address says when one was written."""
    if m := _X.search(url):
        return _day((int(m[2]) >> 22) + 1288834974657)
    if m := _INSTA.search(url):
        n = 0
        for c in m[2][:11]:
            n = n * 64 + _CHARS.index(c)
        return _day((n >> 23) + 1314220021721)
    return None


def read(d: dict, person: str, company: str, website: str = "") -> dict | None:
    """One public post, or None: a profile page, a sign-in box, a namesake, or somebody's private account."""
    url, where = d["url"].split("?")[0] if not re.search(r"\.php", d["url"]) else d["url"], site(d["url"])
    m = _X.search(url) or _INSTA.search(url) or _FACE.search(url)
    if not where or not m:
        return None
    body = re.sub(r"[ \t]+", " ", _BELOW.split(d["text"][:12000], maxsplit=1)[0]).strip()[:3000]
    if len(body) < 40 or _WALL.search(body[:200]):
        return None
    by, key, parts = _letters(m[1] or ""), _letters(names.company_key(company)), [_letters(x) for x in names.name_parts(person)]
    home = _letters(names.site_of(website).split(".")[0]) if website else ""
    whole = f"{d['title']}\n{body}"
    firm = bool(by) and any(len(k) > 2 and re.fullmatch(rf"(?:the|hey|get|team|official)?{re.escape(k)}(?:hq|inc|app|india|us|uk|global|official|careers|jobs|life|news|support|help)?", by) for k in {key, home})
    shown = re.split(r"\s+(?:on (?:X|Twitter|Instagram|Facebook)\b|\(@)|\s*[|•]", d["title"], maxsplit=1)[0]
    own = not firm and len(parts) > 1 and (names.same_name(shown, person) or parts[0] in by and parts[-1] in by)
    names_firm = names.names_company(whole, company, website)
    if own and (where != "X" or not names_firm):
        return None  # Private life, or a namesake.
    if not own and not firm and not (names.names_person(body, person) and names_firm):
        return None
    flat = re.sub(r"\s+", " ", body)
    flat = flat if len(flat) < 90 else flat[:90].rsplit(" ", 1)[0] + "…"
    who = person if own else company if firm else "A post"
    day = written_on(url)
    return apis.doc("post" if own else "article", url, f"{who} on {where}: {flat}", body, publisher=where, day=day or d["date"], date_from="the post's number" if day else "search engine",
                    from_index=True, unsure=not day)


def sift(docs: list[dict], person: str, company: str, website: str = "") -> list[dict]:
    """Everything else stays as it is. Posts go through `read`, whichever search found them."""
    return [x for d in docs for x in [read(d, person, company, website) if site(d["url"]) else d] if x]


async def look(person: str, company: str) -> list[dict]:
    return await apis.search(f"{person} {company}", domains=list(SITES), n=8)

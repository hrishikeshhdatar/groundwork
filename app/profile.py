"""Reads the PDF that LinkedIn makes from a profile (More, Save to PDF). The rep saves it by hand. The app never opens LinkedIn.

Only the top of the profile and the job they hold today are kept. Contact details and earlier jobs are left out, so an old job can't become a reason to write.
"""
import re
from datetime import date

from .rules import dates, text

MARK = "LinkedIn profile saved on"
_NOW = re.compile(r"^((?:[A-Z][a-z]+ )?\d{4})\s*[-–]\s*Present\b", re.I)
_SPAN = re.compile(r"^(?:[A-Z][a-z]+ )?\d{4}\s*[-–]\s*(?:Present|(?:[A-Z][a-z]+ )?\d{4})\b", re.I)
_LENGTH = re.compile(r"^(?:\d+ years?)?\s*(?:\d+ months?)?$|^less than a year$", re.I)
_HEADS = ("contact", "top skills", "languages", "certifications", "honors-awards", "publications", "patents", "summary", "experience", "education")
_PRIVATE = re.compile(r"\S+@\S+|\+?\d[\d\s().-]{7,}\d|\((?:home|mobile|work|linkedin|personal|company|other)\)", re.I)


def read(body: str, today: date | None = None) -> dict | None:
    """None if this isn't a LinkedIn profile."""
    today = today or date.today()
    lines = [re.sub(r"\s+", " ", x).strip() for x in body.splitlines()]
    lines = [x for x in lines if x and not re.match(r"^Page \d+ of \d+$", x)]
    low = [x.lower() for x in lines]
    joined = re.sub(r"\s+", "", body)
    m = re.search(r"linkedin\.com/in/([\w%-]+)", joined)
    if "experience" not in low or not (m or "(linkedin)" in body.lower()):
        return None
    at = low.index("experience")
    slug = re.sub(r"[^a-z]", "", text.fold(m[1]).lower()) if m else ""
    name = spot = None
    for i, x in enumerate(lines[:at]):
        w = [re.sub(r"[^a-z]", "", text.fold(p).lower()) for p in x.split()]
        if 2 <= len(w) <= 5 and all(w) and low[i] not in _HEADS and x[:1].isupper() and slug and all(p in slug for p in (w[0], w[-1])):
            name, spot = x, i
            break
    about = lines[low.index("summary") + 1:at] if "summary" in low[:at] and low.index("summary") < at else []
    headline = []
    if spot is not None:
        stop = low.index("summary") if about else at
        headline = [x for x in lines[spot + 1:stop] if x.lower() not in _HEADS][:3]
    now = next((i for i in range(at + 1, len(lines)) if _NOW.match(lines[i])), None)
    role = company = since = None
    work = []
    if now is not None and now - at >= 3:
        role = lines[now - 1]
        k = now - 2
        if _LENGTH.match(lines[k]) and k - 1 > at:
            k -= 1
        company = lines[k]
        since = _NOW.match(lines[now])[1]
        ends = [low.index("education", at)] if "education" in low[at:] else []
        nxt = next((i for i in range(now + 1, len(lines)) if _SPAN.match(lines[i])), None)
        if nxt:  # Above the next date stand its job title, and the company if it's another one.
            nxt -= 1
            while nxt - 1 > now and (_LENGTH.match(lines[nxt - 1]) or len(lines[nxt - 1].split()) <= 5 and not lines[nxt - 1].endswith((".", "!", "?"))):
                nxt -= 1
        end = min([*ends, nxt or len(lines)])
        work = lines[now + 1:max(now + 1, end)]
    if not name and not role:
        return None
    clean = lambda xs: [y for y in (_PRIVATE.sub("", x).strip() for x in xs) if y and not re.search(r"linkedin\.com|^www\.", y)]
    note = [f"{MARK} {today.day} {today.strftime('%B %Y')}."]
    if name:
        note.append(f"{name}" + (f", {role} at {company}." if role else "."))
    if headline:
        note.append("Headline: " + " ".join(clean(headline)))
    if about:
        note.append("About: " + " ".join(clean(about)))
    if work:
        note.append(f"In this job: " + " ".join(clean(work)))
    return {"name": name or "", "role": (role or "")[:100], "company": (company or "")[:80], "since": since or "", "note": "\n".join(note)[:5800]}


def says(note: str) -> dict | None:
    """What a profile in the rep's note says about the current job."""
    m = re.match(rf"{MARK} (\d+ \w+ \d{{4}})\.\n(.+?), (.+) at (.+)\.(?:\n|$)", note or "")
    return {"date": dates.iso(dates.parse(m[1]) or dates.find(m[1])), "name": m[2], "role": m[3], "company": m[4]} if m else None

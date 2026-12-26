"""Dates. A fact without a date can't be called news, and a vague date never counts as fresh."""
import re
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

_MONTHS = {m: i + 1 for i, m in enumerate(
    "january february march april may june july august september october november december".split())}
_M = "|".join(list(_MONTHS) + ["jan", "feb", "mar", "apr", "jun", "jul", "aug", "sept?", "oct", "nov", "dec"])


def _month(name: str) -> int:
    return next(i for m, i in _MONTHS.items() if m.startswith(name.lower()[:3]))


def parse(value) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, timezone.utc).date()
        except (ValueError, OverflowError, OSError):
            return None
    text = str(value).strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
    try:
        if m:
            return date(*map(int, m.groups()))
        m = re.match(r"(\d{4})-(\d{2})$", text)
        if m:
            return date(int(m[1]), int(m[2]), 1)
        if re.match(r"[A-Z][a-z]{2}, \d", text):
            return parsedate_to_datetime(text).date()
    except (ValueError, TypeError):
        return None
    return find(text)


def find(text: str) -> date | None:
    """The first full date written out in a text."""
    for rx, order in (
        (rf"\b({_M})\.? (\d{{1,2}})(?:st|nd|rd|th)?,? (20\d\d)\b", "mdy"),
        (rf"\b(\d{{1,2}})(?:st|nd|rd|th)? (?:of )?({_M})\.?,? (20\d\d)\b", "dmy"),
    ):
        m = re.search(rx, text or "", re.I)
        if m:
            try:
                return (date(int(m[3]), _month(m[1]), int(m[2])) if order == "mdy" else date(int(m[3]), _month(m[2]), int(m[1])))
            except (ValueError, StopIteration):
                continue
    return None


def age(value, today: date) -> int | None:
    d = parse(value)
    return (today - d).days if d else None


def iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def ago(days: int, today: date) -> str:
    return (today - timedelta(days=days)).isoformat()


def in_words(value, today: date) -> str:
    d = parse(value)
    if not d:
        return "no date"
    n = (today - d).days
    if n < 0:
        return d.strftime("%-d %B %Y")
    if n == 0:
        return "today"
    if n == 1:
        return "yesterday"
    if n < 45:
        return f"{n} days ago"
    return f"in {d.strftime('%B %Y')}"

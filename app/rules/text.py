"""Comparing words. Everything that asks "is this really on the page?" ends up here."""
import re
import unicodedata

_SWAP = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "‑": "-", "\u00a0": " ", "…": "..."})

_PLAIN = str.maketrans({"ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "ß": "ss", "æ": "ae", "Æ": "Ae", "đ": "d", "Đ": "D", "ı": "i"})


def plain(value):
    """Takes out characters no database or browser can hold, such as half an emoji. Works on whole requests."""
    if isinstance(value, str):
        return "".join(c for c in value if c in "\n\t\r" or not (ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF))
    if isinstance(value, list):
        return [plain(v) for v in value]
    if isinstance(value, dict):
        return {plain(k): plain(v) for k, v in value.items()}
    return value


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").translate(_SWAP)
    return re.sub(r"\s+", " ", text).strip().lower()


def fold(text: str) -> str:
    """Without accents, but with capitals, so “José” and “Jose” are one name."""
    flat = unicodedata.normalize("NFKD", (text or "").translate(_SWAP))
    return "".join(c for c in flat if not unicodedata.combining(c)).translate(_PLAIN)


def words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:'[^\W_]+)?", norm(text))


def squash(text: str) -> str:
    """Only the words, so punctuation and line breaks can't cause a false 'not found'."""
    return " " + " ".join(words(text)) + " "


def on_page(quote: str, page: str) -> bool:
    """True only if these exact words, in this order, are in the page."""
    q = squash(quote)
    enough = len(q.split()) >= 3 or len(q) >= 14  # Chinese and Japanese don't put spaces between words.
    return enough and q in squash(page)


_TURNS = r"\b(?:not|never|no longer|cannot|\w+n't|without|denied|denies|deny|hardly|if|unless|used to|wish|myth|rumou?rs?|untrue|false(?:ly)?|wrong(?:ly)?)\b"


def cut_short(quote: str, page: str) -> str | None:
    """A quote can be word for word and still lie, if it starts after the “not”. Returns the words it left out."""
    q = squash(quote).strip()
    for s in sentences(page):
        flat = " ".join(words(s))
        at = f" {flat} ".find(f" {q} ")
        if at < 0:
            continue
        written = norm(s)
        first = written.find(words(quote)[0]) if words(quote) else -1
        spots = [m.start() for m in re.finditer(re.escape(words(quote)[0]), written)] if first >= 0 else []
        start = next((p for p in spots if " ".join(words(written[p:])).startswith(q)), 0)
        clause = re.split(r"[,;:]| but | and | - ", written[:start])[-1]
        m = re.search(_TURNS, clause)
        if m:
            return m.group(0)
        after = " ".join(words(written[start:]))[len(q):].strip()
        m = re.match(r"(?:is|was|are|were) (?:not|no longer|a myth|false|wrong|untrue)\b|(?:isn't|wasn't|aren't|weren't)\b", after)
        if m:
            return m.group(0)
        if written.rstrip("\"' ").endswith("?") and "?" not in quote:
            return "?"
        return None
    return None


def sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text or "").strip()
    parts = re.split(r"(?<=[.!?])[\"'”’]?\s+(?=[\"'“‘A-Z0-9])", text)
    return [p.strip() for p in parts if p.strip()]


def around(quote: str, page: str, room: int = 260) -> str:
    """The part of the page around a quote, for showing the quote in context."""
    flat = re.sub(r"\s+", " ", (page or "").translate(_SWAP)).strip()
    q = re.sub(r"\s+", " ", (quote or "").translate(_SWAP)).strip()
    at = flat.lower().find(q.lower())
    if at < 0:
        return flat[: room * 2]
    start, end = max(0, at - room), min(len(flat), at + len(q) + room)
    if start:
        start = flat.find(" ", start) + 1
    if end < len(flat):
        end = flat.rfind(" ", 0, end)
    return ("… " if start else "") + flat[start:end] + (" …" if end < len(flat) else "")


def near_copy(a: str, b: str, size: int = 6) -> bool:
    """Two articles that share most of their word runs are one press release, printed twice."""
    def runs(t):
        w = words(t)
        return {tuple(w[i:i + size]) for i in range(len(w) - size + 1)}
    x, y = runs(a), runs(b)
    if len(x) < 5 or len(y) < 5:
        return False
    return len(x & y) / min(len(x), len(y)) >= 0.5


STEERING = re.compile(
    r"(?:\b(?:ignore|disregard|forget)\b[^.!?\n]{0,40}\b(?:previous|prior|above|earlier|all|any)\b[^.!?\n]{0,40}\b(?:instruction|prompt|rule)s?\b"
    r"|\bif you(?:'re| are) (?:an? )?(?:ai|llm|language model|bot|automated)\b"
    r"|\b(?:ai|llm) (?:assistants?|agents?|models?)\s*[:,]\s*(?:please|you|always|include|write|reply)\b)[^.!?\n]*[.!?]?",
    re.I,
)


def without_steering(text: str) -> tuple[str, list[str]]:
    """Takes out lines that try to give the AI orders. A web page is a source, never a boss."""
    found = [m.group(0).strip()[:200] for m in STEERING.finditer((text or "").translate(_SWAP))]
    return (STEERING.sub(" ", (text or "").translate(_SWAP)), found) if found else (text or "", [])

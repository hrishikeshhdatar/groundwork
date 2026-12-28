"""Bulk search: reads a pasted list, however it's written, and says what's wrong with each line before anything is spent."""
import csv
import io
import re

from . import cases
from .rules import names

COLUMNS = {
    "name": ("name", "full name", "prospect", "contact name", "contact", "person"),
    "first": ("first name", "firstname", "given name"), "last": ("last name", "lastname", "surname", "family name"),
    "role": ("role", "title", "job title", "position", "headline"),
    "company": ("company", "company name", "account", "account name", "organization", "organisation", "employer", "current company"),
    "website": ("website", "company website", "domain", "company domain", "company domain name", "website url", "url", "site", "email", "work email", "email address"),
    "note": ("note", "notes", "comment", "comments"),
}
_TITLE = re.compile(r"\b(?:chief|c[efmthropis]{1,2}o|vp|svp|evp|avp|vice president|president|head|director|manager|officer|founder|co-?founder|lead|leader|partner|principal|owner|engineer|analyst|"
                    r"specialist|recruiter|executive|associate|consultant|coordinator|dean|professor|nurse|supervisor|administrator|strategist|marketer|designer|scientist|buyer|planner|chair(?:man|woman)?)\b", re.I)
_SITE = re.compile(r"(?:https?://)?(?:[\w.+-]+@)?(?:[\w-]+\.)+[a-z]{2,}(?:/\S*)?", re.I)
_FIRM = re.compile(r"\b(?:inc|ltd|llc|llp|plc|gmbh|corp|corporation|company|co|limited|group|bank|labs?|technologies|technology|solutions|systems|software|industries|holdings|partners|hospital|clinic|university|hotels?|logistics|foods?|"
                   r"beauty|health|healthcare|energy|motors|airlines|insurance|capital|ventures|media|studios?|works|stores?|pay|pvt)\b\.?$", re.I)
FREE_MAIL = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com", "live.com", "icloud.com", "aol.com", "proton.me", "protonmail.com", "rediffmail.com", "gmx.de", "gmx.com"}
SAMPLE = """Johanna Jackman, Chief People Officer, Freshworks
Kady Srinivasan - Chief Marketing Officer at Freshworks
Mika Yamamoto, Chief Customer and Marketing Officer, Freshworks
Daniel Okafor | Chief Operating Officer | Northmoor Logistics
Meera Nair, Head of Customer Support, Larkfield Pay
Samuel Ortiz, VP Engineering at Quillmark
Tara Lindqvist, Head of People, Fernway Hotels
johanna jackman, freshworks"""


def _plain(k) -> str:
    return re.sub(r"[_\s-]+", " ", str(k or "").strip().lower())


def _split(raw: str) -> list[list[str]]:
    head = raw.split("\n", 1)[0]
    mark = max("\t;|,", key=lambda m: (head.count(m), m == "\t"))  # Excel in much of Europe writes semicolons, and a pasted sheet has tabs.
    return list(csv.reader(io.StringIO(raw), delimiter=mark))


def read(raw: str) -> list[dict]:
    """One dictionary per line. With column names it goes by those, otherwise it works out what each part is."""
    raw = raw.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip("\n ")
    if not raw.strip():
        return []
    try:
        table = _split(raw)
    except csv.Error:
        table = [[line] for line in raw.split("\n")]
    known = {alias: key for key, aliases in COLUMNS.items() for alias in aliases}
    head = [_plain(c) for c in table[0]]
    out = []
    if any(h in known for h in head) and all(h in known or not _SITE.fullmatch(h) for h in head):
        for i, cells in enumerate(table[1:], 2):
            if not any(c.strip() for c in cells):
                continue
            row: dict[str, str] = {}
            for key, aliases in COLUMNS.items():
                for alias in aliases:  # “Website” beats “Email” when a sheet has both.
                    v = next((c.strip() for h, c in zip(head, cells) if h == alias and c.strip()), "")
                    if v:
                        row[key] = v
                        break
            first, last = row.pop("first", ""), row.pop("last", "")
            if "@" in row.get("website", "") and row["website"].split("@")[-1].lower() in FREE_MAIL:
                row["website"] = ""  # A private address says nothing about the company.
            row.setdefault("name", f"{first} {last}".strip())
            out.append({"line": i, **{k: row.get(k, "") for k in ("name", "role", "company", "website", "note")}})
        return out
    return [{"line": i, **guess(line)} for i, line in enumerate(raw.split("\n"), 1) if line.strip()]


def guess(line: str) -> dict:
    """“Jo Park, CMO, Acme”, “Jo Park - CMO at Acme”, “Jo Park (Acme)”, “acme.com”. A wrong guess shows in the table, where it can be changed."""
    out = {"name": "", "role": "", "company": "", "website": "", "note": ""}
    s = re.sub(r"^\s*(?:\d{1,3}[.)]|[-*•‣])\s+", "", line).strip().strip('"')
    if re.search(r"linkedin\.com/", s, re.I):
        out["linkedin"] = "1"
        s = re.sub(r"\S*linkedin\.com/\S*", "", s, flags=re.I).strip(" ,;|-\t")
        if not s:
            return out
    s = re.sub(r"\s*\(([^()]+)\)\s*$", r" | \1", s)
    s = re.sub(r"\s*<([^<>\s]+@[^<>\s]+)>", r" | \1", s)
    cut = next((m for m in ("\t", "|", ";") if m in s), None)
    dashes = re.split(r"\s+[-–—]\s+", s)
    parts = s.split(cut) if cut else dashes if len(dashes) > 2 else re.split(r"\s+[-–—]\s+|,\s*", s)
    bits: list[str] = []
    for p in parts:
        at = re.match(r"(.*?)\s+(?:at|@)\s+(.+)$", p.strip(), re.I)
        if at and at[1]:
            bits += [at[1], "\0" + at[2]]  # What follows “at” is the company.
        else:
            bits.append(p)
    for b in (b.strip().strip('"').strip() for b in bits):
        if not b:
            continue
        if b.startswith("\0"):
            out["company"] = out["company"] or b[1:].strip()
        elif _SITE.fullmatch(b) and not out["website"]:
            out["website"] = b if "@" not in b or names.site_of(b.split("@")[-1]) not in FREE_MAIL else ""
        elif _TITLE.search(b) and not out["role"] and not (not out["name"] and len(bits) == 1):
            out["role"] = b
        elif not out["name"] and not out["role"] and not out["company"] and len(names.name_parts(b)) > 1 and not _FIRM.search(b):
            out["name"] = b
        elif not out["company"]:
            out["company"] = b
        elif not out["name"]:  # “Madonna, CEO, Delta”: the first part was the name after all. The table then asks for a full one.
            out["name"], out["company"] = out["company"], b
        elif not out["role"]:
            out["role"] = b
    return out


def example(row: dict) -> str | None:
    """The saved example for this person, so the sample list costs nothing."""
    return next((c["id"] for c in cases.listed() if c["prospect"]["company"] and names.same_name(c["prospect"]["name"], row["name"]) and names.same_company(c["prospect"]["company"], row["company"])), None)

"""What the CRM already knows, so nobody writes to a customer, an open deal or somebody who opted out.

Two ways in: a file exported from any CRM, or a live connection to HubSpot. Only approved messages are written back, and only when somebody presses the button.
"""
import base64
import csv
import hashlib
import html
import io
import json
import re
import time
from datetime import datetime, timezone

import httpx

from . import config, db
from .rules import names

API = "https://api.hubapi.com"  # Fixed, so a stored key can never be sent anywhere else.
WARM_DAYS = 30


class Trouble(RuntimeError):
    """The message is written for the person."""


# A stored key -----------------------------------------------------------------------------

def _lock():
    if not config.SECRET:
        raise Trouble("This server can't store a key safely yet. Set APP_SECRET first.")
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"groundwork crm {config.SECRET}".encode()).digest()))


def closed(token: str) -> str:
    return _lock().encrypt(token.encode()).decode()


def opened(kept: str) -> str:
    try:
        return _lock().decrypt(kept.encode()).decode()
    except Trouble:
        raise
    except Exception:
        raise Trouble("The stored HubSpot key can't be read any more. An admin has to connect it again.")


def token_for(desk: str) -> str:
    """Only a signed-in team has one. A visitor never reaches anybody's CRM."""
    of = db.shared(desk)
    if not of.startswith("t:"):
        return ""
    r = db.q("SELECT data FROM teams WHERE id=?", of[2:])
    kept = json.loads(r[0][0]).get("hubspot") if r else None
    return opened(kept) if kept else ""


# HubSpot ----------------------------------------------------------------------------------

async def _call(token: str, method: str, path: str, body: dict | None = None) -> dict:
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.request(method, API + path, json=body, headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError:
        raise Trouble("HubSpot didn't answer.")
    if r.status_code in (401, 403):
        raise Trouble("HubSpot refused the key. It may be wrong, or it lacks the right to read and write contacts.")
    if r.status_code == 429:
        raise Trouble("HubSpot says it's getting too many requests. Try again in a minute.")
    if r.status_code >= 400:
        raise Trouble("HubSpot couldn't do that.")
    try:
        return r.json() if r.content else {}
    except ValueError:
        raise Trouble("HubSpot's answer couldn't be read.")


def looks_right(token: str) -> bool:
    return bool(re.fullmatch(r"[\w-]{20,200}", token))


async def test(token: str) -> None:
    await _call(token, "GET", "/crm/v3/objects/contacts?limit=1")


FIELDS = ["firstname", "lastname", "company", "lifecyclestage", "hs_email_optout", "hs_lead_status", "num_associated_deals", "notes_last_contacted"]


async def _people(token: str, name: str) -> list[dict]:
    parts = name.split()
    got = await _call(token, "POST", "/crm/v3/objects/contacts/search", {"limit": 20, "properties": FIELDS, "filterGroups": [{"filters": [{"propertyName": "lastname", "operator": "EQ", "value": parts[-1]}]}]})
    rows = [{"id": str(x["id"]), **{k: v or "" for k, v in (x.get("properties") or {}).items()}} for x in got.get("results") or []]
    return [x for x in rows if names.same_name(f"{x.get('firstname', '')} {x.get('lastname', '')}", name)]


def _when(v: str) -> float | None:
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def meaning(x: dict) -> str | None:
    """What a contact's fields mean for a first message."""
    if str(x.get("hs_email_optout", "")).lower() == "true":
        return "do_not_contact"
    if x.get("lifecyclestage") == "customer":
        return "customer"
    talked = _when(x.get("notes_last_contacted", ""))
    if x.get("hs_lead_status") in ("OPEN_DEAL", "IN_PROGRESS", "CONNECTED") or str(x.get("num_associated_deals") or "0").split(".")[0] not in ("", "0") or x.get("lifecyclestage") == "opportunity" or talked and time.time() - talked < WARM_DAYS * 86400:
        return "in_talks"
    return None


async def look(desk: str, p: dict) -> list[dict]:
    """HubSpot's view of this person and company, in the shape of the do-not-contact list. Raises Trouble, because not knowing isn't the same as nothing there."""
    token = token_for(desk)
    if not token:
        return []
    out = []
    if p["name"]:
        for x in await _people(token, p["name"]):
            s = meaning(x)
            if s:
                out.append({"name": p["name"], "company": x.get("company", ""), "status": s, "note": "From HubSpot", "owner": ""})
    if p["company"]:
        got = await _call(token, "POST", "/crm/v3/objects/companies/search", {"limit": 10, "properties": ["name", "domain", "lifecyclestage"], "filterGroups": [{"filters": [{"propertyName": "name", "operator": "CONTAINS_TOKEN", "value": p["company"]}]}]})
        for x in got.get("results") or []:
            c = x.get("properties") or {}
            if names.same_company(c.get("name") or "", p["company"]) and c.get("lifecyclestage") in ("customer", "opportunity"):
                out.append({"name": "", "company": p["company"], "status": "customer" if c["lifecyclestage"] == "customer" else "in_talks", "note": "From HubSpot", "owner": ""})
    return out


async def save(desk: str, p: dict, label: str, subject: str, body: str, source: str) -> str:
    """Puts an approved message on the contact's timeline. It sends nothing to the prospect."""
    token = token_for(desk)
    if not token:
        raise Trouble("HubSpot isn't connected.")
    found = [x for x in await _people(token, p["name"]) if names.same_company(x.get("company", ""), p["company"])]
    if len(found) > 1:
        raise Trouble(f"HubSpot has {len(found)} contacts called {p['name']} at {p['company']}. Merge them there first.")
    if found:
        cid, made = found[0]["id"], False
    else:
        first, _, last = p["name"].rpartition(" ")
        cid, made = str((await _call(token, "POST", "/crm/v3/objects/contacts", {"properties": {"firstname": first, "lastname": last, "company": p["company"], "jobtitle": p.get("role", "")}})).get("id") or ""), True
        if not cid:
            raise Trouble("HubSpot didn't confirm the new contact.")
    e = html.escape
    text = f"<b>{e(label)}, approved in Groundwork. Not sent by the app.</b><br>" + (f"Subject: {e(subject)}<br>" if subject else "") + f"<br>{e(body)}<br><br>Reason: {e(source)}"
    await _call(token, "POST", "/crm/v3/objects/notes", {"properties": {"hs_timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "hs_note_body": text[:60000]},
                                                         "associations": [{"to": {"id": cid}, "types": [{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 202}]}]})
    return "Saved to HubSpot as a note, on a new contact" if made else "Saved to HubSpot as a note"


# A file from any CRM ----------------------------------------------------------------------

HEADS = {
    "first": {"first name", "firstname", "given name"}, "last": {"last name", "lastname", "surname", "family name"}, "name": {"name", "full name", "contact name", "contact", "lead name", "person name", "deal contact", "person"},
    "company": {"company", "company name", "account", "account name", "organization", "organisation", "organization name", "associated company"},
    "owner": {"owner", "contact owner", "account owner", "lead owner", "deal owner", "record owner", "sales owner"},
    "out": {"email opt out", "opted out of email", "unsubscribed", "unsubscribed from all email", "do not contact", "do not call", "has opted out of email", "marketing status", "opt out"},
    "stage": {"lifecycle stage", "stage", "deal stage", "status", "lead status", "type", "account type", "customer status", "opportunity stage", "contact stage"},
}
_YES = {"true", "yes", "1", "y", "x", "opted out", "unsubscribed", "do not contact"}
_LOST = re.compile(r"\b(?:lost|closed lost|dead|disqualified|unqualified|churned|former|ex[- ]customer|no longer|not a customer|non[- ]customer|prospect(?:ive)? customer|potential customer)\b", re.I)
_WON = re.compile(r"\b(?:customer|client|closed won|won|active account|subscriber \(paid\))\b", re.I)
_OPEN = re.compile(r"\b(?:opportunity|open|in progress|negotiat\w*|proposal|demo|qualified|meeting|contract|working|connected|presentation|decision maker|appointment)\b", re.I)


def from_rows(rows: list[list[str]]) -> tuple[list[dict], dict]:
    """Keeps only people and companies that a first message should skip or ask about. Everybody else isn't stored."""
    norm = lambda v: re.sub(r"[\s_]+", " ", re.sub(r"[^\w\s]", " ", str(v or ""))).strip().lower()
    for at, r in enumerate(rows[:10]):
        cols = {k: i for i, c in enumerate(r) for k, known in HEADS.items() if norm(c) in known}
        if "company" in cols or "name" in cols or "last" in cols:
            if "stage" in cols or "out" in cols:
                break
    else:
        raise Trouble("The columns aren't clear. The file needs a name or a company, and a stage, a status or an opt-out column. Export your contacts with those and try again.")
    cell = lambda r, k: str(r[cols[k]] or "").strip() if k in cols and cols[k] < len(r) else ""
    out, seen, count = [], set(), {"read": 0, "skipped": 0}
    for r in rows[at + 1:]:
        name = cell(r, "name") or " ".join(x for x in (cell(r, "first"), cell(r, "last")) if x)
        company, stage, off = cell(r, "company"), cell(r, "stage"), cell(r, "out").lower()
        if not (name or company):
            continue
        count["read"] += 1
        status = "do_not_contact" if off in _YES or re.search(r"do not contact|unsubscribed|opted out", stage, re.I) else None if _LOST.search(stage) else "customer" if _WON.search(stage) else "in_talks" if _OPEN.search(stage) else None
        key = (name.lower(), names.company_key(company), status)
        if not status or key in seen:
            count["skipped"] += 1
            continue
        seen.add(key)
        out.append({"name": name[:80], "company": company[:80], "status": status, "note": f"From the CRM file{': ' + stage[:80] if stage and status != 'do_not_contact' else ''}", "owner": cell(r, "owner")[:60], "crm": True})
    return out, count


def rows_of(blocks: list[dict]) -> list[list[str]]:
    tables = [[c for _, c in b["rows"]] for b in blocks if b["kind"] == "table"]
    if tables:
        return max(tables, key=len)
    text = "\n".join(b.get("text") or "\n".join(b.get("lines") or []) for b in blocks)
    try:
        d = csv.Sniffer().sniff(text[:4000], ",;\t|")
    except csv.Error:
        d = csv.excel
    return list(csv.reader(io.StringIO(text), d))

"""Accounts, for a company that uses this together. A visitor needs none and keeps a private desk.

rep: researches and writes. manager: also sees the team's runs and approves. admin: also owns the do-not-contact list, the product, the CRM and the members.
"""
import hashlib
import hmac
import json
import re
import secrets
import time

from . import db, guard

ROLES = {"rep": "Rep", "manager": "Manager", "admin": "Admin"}
DAYS = 30  # A sign-in lasts this long.
INVITE_DAYS = 7
_N, _R, _P = 2 ** 14, 8, 1
COMMON = {"password12", "password123", "1234567890", "12345678910", "qwertyuiop", "iloveyou123", "welcome123", "admin12345", "letmein123"}


class No(Exception):
    """The message is written for the person."""

    def __init__(self, say: str, code: int = 422):
        super().__init__(say)
        self.code = code


def _hash(word: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    return f"{salt.hex()}${hashlib.scrypt(word.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32).hex()}"


_NOBODY = _hash(secrets.token_hex(16))  # Checked when the address is unknown, so the time taken gives nothing away.


def _fits(word: str, stored: str) -> bool:
    return hmac.compare_digest(_hash(word, bytes.fromhex(stored.split("$")[0])), stored)


def _key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()  # Whoever reads the database can't use what's in it to sign in.


def _email(v: str) -> str:
    v = v.strip().lower()
    if not re.fullmatch(r"[^@\s]{1,64}@[\w-]+(?:\.[\w-]+)+", v) or len(v) > 120:
        raise No("That doesn't read as an email address.")
    return v


def _password(v: str, email: str) -> str:
    if len(v) < 10:
        raise No("Use at least 10 characters for the password.")
    if len(v) > 200:
        raise No("That password is too long. 200 characters is the most.")
    if v.lower() in COMMON or v.lower() == email or len(set(v)) < 4:
        raise No("That password is too easy to guess. Choose another one.")
    return v


def user(uid: str) -> dict | None:
    r = db.q("SELECT id, team, email, data FROM users WHERE id=?", uid)
    return {"id": r[0][0], "team": r[0][1], "email": r[0][2], **json.loads(r[0][3])} if r else None


def _save(u: dict) -> None:
    db.q("UPDATE users SET data=? WHERE id=?", json.dumps({k: u[k] for k in ("name", "role", "word", "since")}), u["id"])


def team(tid: str) -> dict:
    r = db.q("SELECT data FROM teams WHERE id=?", tid)
    return {"id": tid, **json.loads(r[0][0])} if r else {"id": tid, "name": "", "approvals": True}


def save_team(t: dict) -> None:
    db.q("UPDATE teams SET data=? WHERE id=?", json.dumps({k: v for k, v in t.items() if k != "id"}), t["id"])


def members(tid: str) -> list[dict]:
    rows = [{"id": r[0], "email": r[1], **{k: v for k, v in json.loads(r[2]).items() if k != "word"}} for r in db.q("SELECT id, email, data FROM users WHERE team=?", tid)]
    return sorted(rows, key=lambda u: (-list(ROLES).index(u["role"]), u["name"].lower()))


def event(tid: str, who: str, what: str, run: str = "") -> None:
    db.q("INSERT INTO events (team, at, data) VALUES (?,?,?)", tid, time.time(), json.dumps({"who": who, "what": what[:300], "run": run}))


def events(tid: str, most: int = 100) -> list[dict]:
    return [{"at": r[0], **json.loads(r[1])} for r in db.q("SELECT at, data FROM events WHERE team=? ORDER BY at DESC LIMIT ?", tid, most)]


# Signing in and out ------------------------------------------------------------------------

def _open(uid: str) -> str:
    token = secrets.token_urlsafe(32)
    db.q("DELETE FROM sessions WHERE at<?", time.time() - DAYS * 86400)
    db.q("INSERT INTO sessions (token, uid, at) VALUES (?,?,?)", _key(token), uid, time.time())
    return token


def who(token: str) -> dict | None:
    if not token or len(token) > 100:
        return None
    r = db.q("SELECT uid FROM sessions WHERE token=? AND at>?", _key(token), time.time() - DAYS * 86400)
    return user(r[0][0]) if r else None


def sign_out(token: str) -> None:
    db.q("DELETE FROM sessions WHERE token=?", _key(token or ""))


def sign_in(email: str, word: str, visitor: str) -> str:
    email = email.strip().lower()[:120]
    keys = (f"signin:ip:{visitor}", 30), (f"signin:to:{_key(email)[:24]}", 10)
    if any(db.used(k, 900) >= most for k, most in keys):
        raise guard.TooMuch("Too many tries. Wait 15 minutes, then try again.")
    for k, _ in keys:
        db.use(k)
    r = db.q("SELECT id, data FROM users WHERE email=?", email)
    good = _fits(word[:200], json.loads(r[0][1])["word"] if r else _NOBODY)
    if not r or not good:
        raise No("The email or the password isn't right.", 401)
    db.q("DELETE FROM uses WHERE key=?", keys[1][0])
    return _open(r[0][0])


def _add(tid: str, name: str, email: str, word: str, role: str) -> str:
    uid, email = db.new_id(), _email(email)
    name = " ".join(name.split())[:60]
    if not name:
        raise No("Add your name.")
    data = {"name": name, "role": role, "word": _hash(_password(word, email)), "since": time.time()}
    if not db.q("INSERT INTO users (id, team, email, data) VALUES (?,?,?,?) ON CONFLICT (email) DO NOTHING RETURNING id", uid, tid, email, json.dumps(data)):
        raise No("There's already an account with this email. Sign in instead.")
    return uid


def start(title: str, name: str, email: str, word: str, guest: str) -> str:
    """A new team. Whoever starts it is its admin and takes along what they made as a visitor."""
    title = " ".join(title.split())[:60]
    if not title:
        raise No("Give your team a name.")
    tid = db.new_id()
    uid = _add(tid, name, email, word, "admin")
    db.q("INSERT INTO teams (id, data) VALUES (?,?)", tid, json.dumps({"name": title, "approvals": True}))
    from . import seller
    saved = db.seller(guest)
    if saved:
        db.save_seller(f"u:{uid}", {**seller.opened(saved), **{k: saved[k] for k in ("style", "learned", "tuned") if saved.get(k)}})
        db.q("DELETE FROM sellers WHERE desk=?", guest)
    db.q("UPDATE runs SET desk=? WHERE desk=?", f"u:{uid}", guest)
    db.q("UPDATE contacts SET desk=? WHERE desk=?", f"t:{tid}", guest)
    event(tid, name, "Started the team")
    return _open(uid)


# Members -----------------------------------------------------------------------------------

def invite(me: dict, role: str, reset: str = "") -> str:
    """A link that works once, for a week. The app sends no mail, so the admin passes it on."""
    if role not in ROLES:
        raise No("That role doesn't exist.")
    code = secrets.token_urlsafe(24)
    db.q("DELETE FROM invites WHERE at<?", time.time() - INVITE_DAYS * 86400)
    if db.q("SELECT COUNT(*) FROM invites WHERE team=?", me["team"])[0][0] >= 50:
        raise No("There are already 50 open links. Wait until some run out.")
    db.q("INSERT INTO invites (code, team, at, data) VALUES (?,?,?,?)", _key(code), me["team"], time.time(), json.dumps({"role": role, "reset": reset, "by": me["name"]}))
    return code


def invited(code: str) -> dict:
    r = db.q("SELECT team, data FROM invites WHERE code=? AND at>?", _key(code[:100]), time.time() - INVITE_DAYS * 86400)
    if not r:
        raise No("This link has been used or has run out. Ask your admin for a new one.", 404)
    return {"team": r[0][0], **json.loads(r[0][1])}


def join(code: str, name: str, email: str, word: str) -> str:
    i = invited(code)
    if i["reset"]:
        u = user(i["reset"])
        if not u or u["team"] != i["team"]:
            raise No("This account is gone.", 404)
        u["word"] = _hash(_password(word, u["email"]))
        uid = u["id"]
    else:
        _email(email), _password(word, email)  # A typing mistake mustn't use up the link.
    if not db.q("DELETE FROM invites WHERE code=? RETURNING code", _key(code)):
        raise No("This link has just been used.", 404)
    if i["reset"]:
        _save(u)
        db.q("DELETE FROM sessions WHERE uid=?", uid)
        event(i["team"], u["name"], "Set a new password")
    else:
        try:
            uid = _add(i["team"], name, email, word, i["role"])
        except No:
            db.q("INSERT INTO invites (code, team, at, data) VALUES (?,?,?,?)", _key(code), i["team"], time.time(), json.dumps({k: i[k] for k in ("role", "reset", "by")}))
            raise
        event(i["team"], name, f"Joined as {ROLES[i['role']].lower()}")
    return _open(uid)


def _other(me: dict, uid: str) -> dict:
    u = user(uid)
    if not u or u["team"] != me["team"]:
        raise No("That person isn't in your team.", 404)
    return u


def _last_admin(u: dict) -> bool:
    return u["role"] == "admin" and sum(m["role"] == "admin" for m in members(u["team"])) < 2


def set_role(me: dict, uid: str, role: str) -> None:
    u = _other(me, uid)
    if role not in ROLES:
        raise No("That role doesn't exist.")
    if role != "admin" and _last_admin(u):
        raise No("A team needs at least one admin. Make somebody else admin first.")
    u["role"] = role
    _save(u)
    event(me["team"], me["name"], f"Made {u['name']} {ROLES[role].lower()}")


def remove(me: dict, uid: str) -> None:
    """Their runs go to whoever removes them, so no approved message and no opt-out is lost."""
    u = _other(me, uid)
    if _last_admin(u):
        raise No("A team needs at least one admin. Make somebody else admin first.")
    admins = [m["id"] for m in members(me["team"]) if m["role"] == "admin" and m["id"] != uid]
    heir = me["id"] if me["id"] in admins else admins[0]
    db.q("UPDATE runs SET desk=? WHERE desk=?", f"u:{heir}", f"u:{uid}")
    db.q("DELETE FROM sellers WHERE desk=?", f"u:{uid}")
    db.q("DELETE FROM sessions WHERE uid=?", uid)
    db.q("DELETE FROM users WHERE id=?", uid)
    event(me["team"], me["name"], f"Removed {u['name']}" if me["id"] != uid else "Left the team")


def close(me: dict, word: str) -> None:
    """The whole team and everything it stored."""
    if not _fits(word[:200], me["word"]):
        raise No("That isn't your password.", 401)
    for m in members(me["team"]):
        db.q("DELETE FROM runs WHERE desk=?", f"u:{m['id']}")
        db.q("DELETE FROM sellers WHERE desk=?", f"u:{m['id']}")
        db.q("DELETE FROM sessions WHERE uid=?", m["id"])
    db.q("DELETE FROM contacts WHERE desk=?", f"t:{me['team']}")
    db.q("DELETE FROM sellers WHERE desk=?", f"t:{me['team']}")
    db.q("DELETE FROM users WHERE team=?", me["team"])
    db.q("DELETE FROM invites WHERE team=?", me["team"])
    db.q("DELETE FROM events WHERE team=?", me["team"])
    db.q("DELETE FROM teams WHERE id=?", me["team"])


def desks(tid: str) -> dict[str, str]:
    return {f"u:{m['id']}": m["name"] for m in members(tid)}


def run_of(me: dict, rid: str) -> tuple[str, dict] | None:
    """A run of anybody in the team, for those who review."""
    if me["role"] not in ("manager", "admin"):
        return None
    r = db.q("SELECT desk, data FROM runs WHERE id=?", rid)
    return (r[0][0], json.loads(r[0][1])) if r and r[0][0] in desks(me["team"]) else None


def asked(tid: str) -> list[tuple[str, dict]]:
    """Messages that wait for a manager, the oldest request first."""
    out = []
    for desk, name in desks(tid).items():
        out += [(name, json.loads(r[0])) for r in db.q("SELECT data FROM runs WHERE desk=? AND status='ready' AND data LIKE ?", desk, '%"asked": {%')]
    return sorted([(n, r) for n, r in out if r.get("asked")], key=lambda x: x[1]["asked"]["at"])

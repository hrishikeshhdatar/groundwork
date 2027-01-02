"""Storage. SQLite needs no setup. With DATABASE_URL it uses Postgres, so a free host that wipes its disk loses nothing."""
import json
import os
import threading
import time
import uuid

from . import config

_lock = threading.RLock()
_conn = None
PG = bool(config.DATABASE_URL)

TABLES = [
    "CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, desk TEXT NOT NULL, created DOUBLE PRECISION NOT NULL, status TEXT NOT NULL, live INTEGER NOT NULL, data TEXT NOT NULL)",
    "CREATE INDEX IF NOT EXISTS runs_desk ON runs (desk, created)",
    "CREATE TABLE IF NOT EXISTS contacts (id TEXT PRIMARY KEY, desk TEXT NOT NULL, created DOUBLE PRECISION NOT NULL, data TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS claims (id TEXT PRIMARY KEY, at DOUBLE PRECISION NOT NULL)",
    "CREATE TABLE IF NOT EXISTS uses (key TEXT NOT NULL, at DOUBLE PRECISION NOT NULL, n INTEGER NOT NULL)",
    "CREATE INDEX IF NOT EXISTS uses_key ON uses (key, at)",
    "CREATE TABLE IF NOT EXISTS sellers (desk TEXT PRIMARY KEY, data TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS teams (id TEXT PRIMARY KEY, data TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, team TEXT NOT NULL, email TEXT NOT NULL UNIQUE, data TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, uid TEXT NOT NULL, at DOUBLE PRECISION NOT NULL)",
    "CREATE TABLE IF NOT EXISTS invites (code TEXT PRIMARY KEY, team TEXT NOT NULL, at DOUBLE PRECISION NOT NULL, data TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS events (team TEXT NOT NULL, at DOUBLE PRECISION NOT NULL, data TEXT NOT NULL)",
    "CREATE INDEX IF NOT EXISTS events_team ON events (team, at)",
]


def _connect():
    if PG:
        import psycopg
        return psycopg.connect(config.DATABASE_URL, autocommit=True, prepare_threshold=None)  # Pooled addresses, such as Neon's, can't keep prepared statements.
    import sqlite3
    os.makedirs(os.path.dirname(config.SQLITE_PATH) or ".", exist_ok=True)
    c = sqlite3.connect(config.SQLITE_PATH, check_same_thread=False, isolation_level=None)
    c.execute("PRAGMA journal_mode=WAL")
    return c


def _lost(e: Exception) -> bool:
    import psycopg
    return isinstance(e, (psycopg.OperationalError, psycopg.InterfaceError))


def q(sql: str, *args) -> list[tuple]:
    global _conn
    args = tuple(a.replace("\x00", "") if isinstance(a, str) else a for a in args)  # Postgres refuses this character, and no name or text needs it.
    with _lock:
        for attempt in (0, 1):
            try:
                if _conn is None:
                    _conn = _connect()
                    if PG:
                        with _conn.transaction():
                            _conn.execute("SELECT pg_advisory_xact_lock(7201)")  # Two servers starting at once take turns making the tables.
                            for t in TABLES:
                                _conn.execute(t)
                    else:
                        for t in TABLES:
                            _conn.execute(t)
                cur = _conn.execute(sql.replace("?", "%s") if PG else sql, args)
                return cur.fetchall() if cur.description else []
            except Exception as e:
                # A hosted Postgres closes idle connections. Connect again, once.
                if attempt or not PG or not _lost(e):
                    raise
                _conn = None
    return []


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def add_run(desk: str, run: dict) -> dict:
    run = {"id": new_id(), "created": time.time(), **run}
    q("INSERT INTO runs (id, desk, created, status, live, data) VALUES (?,?,?,?,?,?)", run["id"], desk, run["created"], run["status"], int(run["mode"] == "live"), json.dumps(run))
    return run


def save_run(run: dict) -> None:
    q("UPDATE runs SET status=?, data=? WHERE id=?", run["status"], json.dumps(run), run["id"])


def get_run(desk: str, rid: str) -> dict | None:
    r = q("SELECT data FROM runs WHERE id=? AND desk=?", rid, desk)
    return json.loads(r[0][0]) if r else None


def runs(desk: str, most: int = 300) -> list[dict]:
    return [json.loads(r[0]) for r in q("SELECT data FROM runs WHERE desk=? ORDER BY created DESC LIMIT ?", desk, most)]


def runs_in(desk: str, batch: str) -> list[dict]:
    """The runs of one list, in the order of the list."""
    return [json.loads(r[0]) for r in q("SELECT data FROM runs WHERE desk=? AND data LIKE ? ORDER BY created", desk, f'%"batch": {{"id": "{batch}"%')]


def open_ids(desk: str) -> list[str]:
    return [r[0] for r in q("SELECT id FROM runs WHERE desk=? AND status IN ('queued','working') ORDER BY created", desk)]


def hand_over(before: str, desk: str) -> None:
    q("UPDATE runs SET desk=? WHERE desk=?", desk, before)


def move(run: dict, before: str, **changes) -> bool:
    """Changes a run only if nobody else has moved it on in the meantime."""
    run.update(changes)
    return bool(q("UPDATE runs SET status=?, data=? WHERE id=? AND status=? RETURNING id", run["status"], json.dumps(run), run["id"], before))


def claim(rid: str, stale: float) -> float | None:
    """A ticket for exactly one caller, whichever server it's on. A claim left by a server that died runs out."""
    now = time.time()
    q("DELETE FROM claims WHERE id=? AND at<?", rid, time.time() - stale)
    return now if q("INSERT INTO claims (id, at) VALUES (?,?) ON CONFLICT (id) DO NOTHING RETURNING id", rid, now) else None


def renew(rid: str, ticket: float) -> float | None:
    """Still working on it. None if somebody else has taken over."""
    now = time.time()
    return now if q("UPDATE claims SET at=? WHERE id=? AND at=? RETURNING id", now, rid, ticket) else None


def release(rid: str, ticket: float) -> None:
    q("DELETE FROM claims WHERE id=? AND at=?", rid, ticket)


def unfinished() -> list[tuple[str, dict]]:
    return [(r[0], json.loads(r[1])) for r in q("SELECT desk, data FROM runs WHERE status IN ('working','queued')")]


def delete_run(desk: str, rid: str) -> None:
    q("DELETE FROM runs WHERE id=? AND desk=?", rid, desk)


def use(key: str, n: int = 1) -> None:
    now = time.time()
    if n:
        q("INSERT INTO uses (key, at, n) VALUES (?,?,?)", key, now, n)
    if int(now * 1000) % 20 == 0:
        q("DELETE FROM uses WHERE at<?", now - 2 * 86400)


def used(key: str, window: float) -> int:
    return q("SELECT COALESCE(SUM(n),0) FROM uses WHERE key=? AND at>?", key, time.time() - window)[0][0]


def forget(desk: str) -> None:
    """Everything this desk has stored."""
    for t in ("runs", "contacts", "sellers"):
        q(f"DELETE FROM {t} WHERE desk=?", desk)


def live_today(desk: str | None = None) -> int:
    """From the runs and from the ledger, whichever is higher. Deleting a run doesn't give its search back."""
    return max(_live_runs(desk), used(f"live:desk:{desk}" if desk else "live:all", 86400))


def _live_runs(desk: str | None = None) -> int:
    since = time.time() - 86400
    if desk:
        return q("SELECT COUNT(*) FROM runs WHERE live=1 AND created>? AND desk=?", since, desk)[0][0]
    return q("SELECT COUNT(*) FROM runs WHERE live=1 AND created>?", since)[0][0]


def shared(desk: str) -> str:
    """Who a desk's list and product belong to. A guest has their own. Everybody in a team shares the team's.
    A visitor can't name these desks: a cookie never holds a colon."""
    if not desk.startswith("u:"):
        return desk
    r = q("SELECT team FROM users WHERE id=?", desk[2:])
    return f"t:{r[0][0]}" if r else desk


def waiting_behind(most: int = 30) -> list[tuple[str, str]]:
    """Runs that the server carries on with by itself, oldest first. Ones that somebody is already on are left out."""
    alive = time.time() - 35
    return [(r[0], r[1]) for r in q("SELECT r.desk, r.id FROM runs r WHERE r.status IN ('queued','working') AND r.data LIKE ? AND NOT EXISTS (SELECT 1 FROM claims c WHERE c.id=r.id AND c.at>?) ORDER BY r.created LIMIT ?", '%"background": true%', alive, most)]


def contacts(desk: str) -> list[dict]:
    return [{"id": r[0], **json.loads(r[1])} for r in q("SELECT id, data FROM contacts WHERE desk=? ORDER BY created DESC", shared(desk))]


def add_contact(desk: str, c: dict) -> dict:
    i = new_id()
    q("INSERT INTO contacts (id, desk, created, data) VALUES (?,?,?,?)", i, shared(desk), time.time(), json.dumps(c))
    return {"id": i, **c}


def swap_contacts(desk: str, rows: list[dict]) -> None:
    """A new CRM file takes the place of the last one. What was added by hand stays."""
    of, old = shared(desk), [c["id"] for c in contacts(desk) if c.get("crm")]
    for at in range(0, len(rows), 200):  # Many at once. One by one, a big file would take minutes on a hosted database.
        part = rows[at:at + 200]
        q("INSERT INTO contacts (id, desk, created, data) VALUES " + ",".join(["(?,?,?,?)"] * len(part)), *[v for c in part for v in (new_id(), of, time.time(), json.dumps(c))])
    for at in range(0, len(old), 200):
        part = old[at:at + 200]
        q("DELETE FROM contacts WHERE desk=? AND id IN (" + ",".join("?" * len(part)) + ")", of, *part)


def delete_contact(desk: str, cid: str) -> None:
    q("DELETE FROM contacts WHERE id=? AND desk=?", cid, shared(desk))


TEAMS_OWN = ("own", "tuned")  # The product and its points are the team's. Tone, lessons and the choice of seller are each rep's.


def seller(desk: str) -> dict | None:
    of = shared(desk)
    if of == desk:
        return _seller(desk)
    mine, theirs = _seller(desk) or {}, _seller(of) or {}
    own = theirs.get("own")
    pick = mine.get("pick") or ("own" if own else "loopback")
    return {**mine, "own": own, "tuned": theirs.get("tuned"), "pick": "loopback" if pick == "own" and not own else pick}


def save_seller(desk: str, s: dict) -> None:
    of = shared(desk)
    if of == desk:
        return _save_seller(desk, s)
    _save_seller(desk, {k: v for k, v in s.items() if k not in TEAMS_OWN})
    _save_seller(of, {**(_seller(of) or {}), **{k: s.get(k) for k in TEAMS_OWN}})


def _seller(desk: str) -> dict | None:
    r = q("SELECT data FROM sellers WHERE desk=?", desk)
    return json.loads(r[0][0]) if r else None


def _save_seller(desk: str, s: dict) -> None:
    q("INSERT INTO sellers (desk, data) VALUES (?,?) ON CONFLICT (desk) DO UPDATE SET data=excluded.data", desk, json.dumps(s))

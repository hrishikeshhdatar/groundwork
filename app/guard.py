"""Keeps one visitor from hurting everybody else: size limits, speed limits and a daily share of the paid services.

Visitors are told apart by their network address. Only a scrambled form of it is stored, and only for a day.
"""
import hashlib
import hmac
import re
import time
from collections import deque

from . import config, db

MOST_BODY = 4_500_000
DEEPEST = 30
_SALT = hashlib.sha256(f"groundwork {config.DATABASE_URL or config.SQLITE_PATH}".encode()).digest()
_STRINGS = re.compile(rb'"(?:[^"\\]|\\.)*"', re.S)
_recent: dict[str, deque] = {}


class TooMuch(Exception):
    """The message is written for the person."""


def who(request) -> str:
    """Behind Vercel the real address comes in a header that visitors can't fake. Anywhere else such a header is ignored."""
    ip = (request.headers.get("x-vercel-forwarded-for") or request.headers.get("x-real-ip") or "").split(",")[0].strip() if config.ON_VERCEL else ""
    ip = ip or (request.client.host if request.client else "")
    if ":" in ip:  # One home or phone owns a whole block of these addresses.
        ip = ":".join(ip.split(":")[:4])
    return hmac.new(_SALT, ip.encode(), hashlib.sha256).hexdigest()[:20]


def too_fast(visitor: str, most: int = 900, window: int = 60) -> bool:
    """A quick count in memory, for every request. Three open tabs that refresh stay far below it."""
    now = time.time()
    if len(_recent) > 5000:
        _recent.clear()
    d = _recent.setdefault(visitor, deque())
    while d and d[0] < now - window:
        d.popleft()
    d.append(now)
    return len(d) > most


def spend(what: str, visitor: str, desk: str, n: int, most: int, window: int, say: str) -> None:
    """Counts in the database, so it holds across servers, and a new cookie doesn't reset it."""
    keys = [f"{what}:ip:{visitor}", f"{what}:desk:{desk}"]
    if n and any(db.used(k, window) + n > most for k in keys):
        raise TooMuch(say)
    for k in keys:
        db.use(k, n)


def depth(body: bytes) -> int:
    deep = most = 0
    for c in re.findall(rb"[\[{\]}]", _STRINGS.sub(b"", body)):
        deep += 1 if c in b"[{" else -1
        if deep > most:
            most = deep
            if most > DEEPEST:
                break
    return most


class Door:
    """Reads the whole request first, and turns away what is too big or nested too deep. A parser never sees it."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        head = {k.lower(): v for k, v in scope["headers"]}
        said = head.get(b"content-length", b"0")
        if not said.isdigit() or int(said) > MOST_BODY:
            return await self.no(send, 413, "This is too big. The most is 4 MB.")
        body = bytearray()
        while True:
            m = await receive()
            if m["type"] == "http.disconnect":
                return
            body += m.get("body", b"")
            if len(body) > MOST_BODY:
                return await self.no(send, 413, "This is too big. The most is 4 MB.")
            if not m.get("more_body"):
                break
        if b"octet-stream" not in head.get(b"content-type", b"") and body[:1] in (b"{", b"[", b" ", b"\n", b"\t", b"\r") and depth(bytes(body)) > DEEPEST:
            return await self.no(send, 422, "Something in the form doesn't fit. Check it and try again.")
        sent = False

        async def again():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()
        await self.app(scope, again, send)

    async def no(self, send, code: int, say: str):
        import json
        out = json.dumps({"detail": say}).encode()
        await send({"type": "http.response.start", "status": code, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(out)).encode()), (b"connection", b"close"), (b"x-content-type-options", b"nosniff")]})
        await send({"type": "http.response.body", "body": out})

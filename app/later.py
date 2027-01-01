"""Lists that go on when the tab is closed.

Vercel stops a server at 300 seconds. So the server takes a few people at a time, and when its time is nearly up it asks a fresh copy of itself to carry on. The queue is
the database. If a link of that chain breaks, the next visitor or the daily check starts it again.
"""
import asyncio
import hashlib
import hmac
import time

import httpx

from . import config, db, engine

START_UNTIL, STOP_AT = 110, 282  # Seconds: no new person after the first, and everything ends at the second.
TRIES = 4


def on() -> bool:
    return config.HELD and bool(config.PUBLIC_URL and config.SECRET)


def key() -> str:
    return hmac.new(f"groundwork tick {config.SECRET}".encode(), b"carry on", hashlib.sha256).hexdigest()


def mine(given: str) -> bool:
    return on() and hmac.compare_digest(given.encode(), key().encode())


async def kick() -> bool:
    """Asks for a worker and doesn't wait for it to finish. Vercel lets it go on after the caller has hung up."""
    if not on():
        return False
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(3, connect=6)) as c:
            r = await c.post(f"{config.PUBLIC_URL}/api/tick", headers={"X-Groundwork": "1", "X-Tick": key()})
        return r.status_code < 400
    except httpx.ReadTimeout:
        return True
    except httpx.HTTPError as e:
        print(f"the next worker couldn't be started: {type(e).__name__}", flush=True)
        return False


def running() -> bool:
    return bool(db.q("SELECT 1 FROM claims WHERE id='tick' AND at>?", time.time() - engine.SILENCE))


async def wake() -> None:
    """Starts a worker if there is work and nobody is on it."""
    if on() and not running() and db.waiting_behind(1):
        await kick()


async def work() -> int:
    ticket = db.claim("tick", engine.SILENCE)
    if not ticket:
        return 0
    begun, active, done = time.time(), {}, 0
    try:
        while True:
            ticket = db.renew("tick", ticket)
            if not ticket:
                return done
            age = time.time() - begun
            left = db.waiting_behind()
            if age < START_UNTIL:
                for desk, rid in left:
                    if len(active) >= config.BULK_AT_ONCE:
                        break
                    if rid in active:
                        continue
                    if db.used(f"try:{rid}", 86400) >= TRIES:
                        run = db.get_run(desk, rid)
                        if run:
                            engine.fail(run, run["next"] or "records", "This one was tried four times and didn't finish. Open it and try again.")
                            db.save_run(run)
                        continue
                    db.use(f"try:{rid}")
                    active[rid] = asyncio.create_task(engine.hold(desk, rid))
            if not active:
                if left and age < START_UNTIL:
                    await asyncio.sleep(2)
                    continue
                break
            ended, _ = await asyncio.wait(active.values(), timeout=engine.BEAT)
            for rid in [r for r, t in active.items() if t in ended]:
                t = active.pop(rid)
                done += bool(not t.cancelled() and not t.exception() and t.result())
            if time.time() - begun > STOP_AT:
                break
    finally:
        for t in active.values():
            t.cancel()
        await asyncio.gather(*active.values(), return_exceptions=True)
        if ticket:
            db.release("tick", ticket)
    if db.waiting_behind(1):
        await kick()
    return done

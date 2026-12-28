"""Hosts that only work while a request is open, such as Vercel."""
import asyncio

from app import config, db, engine


def test_a_held_run_waits_for_the_browser_and_is_done_once(web, monkeypatch):
    monkeypatch.setattr(config, "HELD", True)
    rid = web.post("/api/runs", json={"case": "their_words"}).json()["id"]
    assert web.get(f"/api/runs/{rid}").json()["status"] == "queued"
    assert web.post(f"/api/runs/{rid}/work").json() == {"worked": True}
    assert web.get(f"/api/runs/{rid}").json()["status"] == "ready"
    assert web.post(f"/api/runs/{rid}/work").json() == {"worked": False}
    assert web.get(f"/api/runs/{rid}").json()["status"] == "ready"


def test_only_one_server_gets_a_run():
    assert db.claim("x1", 310) and not db.claim("x1", 310)
    ticket = db.claim("x1", -1)  # The first server died and its claim ran out.
    db.release("x1", ticket - 1)  # An old ticket opens nothing.
    assert ticket and not db.claim("x1", 310)
    newer = db.renew("x1", ticket)
    assert newer and db.renew("x1", ticket - 1) is None
    db.release("x1", newer)
    assert db.claim("x1", 310)


def test_a_refresh_in_the_middle_loses_nothing(web, monkeypatch):
    """The request that did the work is cut off. The next one carries on at once, and finished steps stay finished."""
    monkeypatch.setattr(config, "HELD", True)
    monkeypatch.setattr(config, "PACE", 0.15)
    rid = web.post("/api/runs", json={"case": "their_words"}).json()["id"]
    desk = web.cookies["desk"]

    async def cut():
        t = asyncio.create_task(engine.hold(desk, rid))
        while db.get_run(desk, rid)["steps"]["person"]["state"] != "done":
            await asyncio.sleep(0.02)
        t.cancel()
        await asyncio.gather(t, return_exceptions=True)
        first = db.get_run(desk, rid)
        return first, await engine.hold(desk, rid)

    first, went_on = asyncio.run(cut())
    last = db.get_run(desk, rid)
    assert first["status"] == "working" and went_on and last["status"] == "ready"
    assert last["steps"]["person"]["at"] == first["steps"]["person"]["at"]  # Not done twice.


def test_a_server_that_was_overtaken_stops(web, monkeypatch):
    monkeypatch.setattr(config, "HELD", True)
    monkeypatch.setattr(config, "PACE", 0.3)
    monkeypatch.setattr(engine, "BEAT", 0.05)
    rid = web.post("/api/runs", json={"case": "their_words"}).json()["id"]
    desk = web.cookies["desk"]

    async def overtaken():
        t = asyncio.create_task(engine.hold(desk, rid))
        await asyncio.sleep(0.12)
        db.q("UPDATE claims SET at=1 WHERE id=?", rid)
        return await t

    assert asyncio.run(overtaken()) is False


def test_a_dead_servers_run_is_picked_up(web, monkeypatch):
    monkeypatch.setattr(config, "HELD", True)
    rid = web.post("/api/runs", json={"case": "bad_news"}).json()["id"]
    desk = web.cookies["desk"]
    run = db.get_run(desk, rid)
    run.update(status="working", next="records")
    db.save_run(run)
    assert web.post(f"/api/runs/{rid}/work").json() == {"worked": True}
    assert web.get(f"/api/runs/{rid}").json()["status"] == "ready"


def test_nobody_can_work_on_another_desks_run(web, monkeypatch):
    monkeypatch.setattr(config, "HELD", True)
    rid = web.post("/api/runs", json={"case": "quiet"}).json()["id"]
    web.cookies.clear()
    assert web.post(f"/api/runs/{rid}/work").status_code == 404


def test_elsewhere_the_work_request_does_nothing():
    assert asyncio.run(engine.hold("d", "r")) is False

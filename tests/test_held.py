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
    assert db.claim("x1", -1)  # The first server died and its claim ran out.
    db.release("x1")
    assert db.claim("x1", 310)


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

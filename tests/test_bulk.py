"""Bulk search: reading any list, warning before anything is spent, and running it."""
import time

import pytest

from app import bulk, config, db, engine
from tests.conftest import settle
from tests.test_live import set_up


def check(web, text, **more):
    return web.post("/api/bulk/check", json={"text": text, **more}).json()


def run(web, rows, **more):
    return web.post("/api/bulk", json={"rows": rows, **more})


def done(web, bid, most=400):
    for _ in range(most):
        b = web.get(f"/api/bulk/{bid}").json()
        if not any(r["status"] in ("queued", "working") for r in b["runs"]):
            return b["runs"]
        time.sleep(0.03)
    raise AssertionError([r["status"] for r in b["runs"]])


@pytest.mark.parametrize("line,name,role,company,website", [
    ("Jo Park, CMO, Acme", "Jo Park", "CMO", "Acme", ""), ("Jo Park - Head of Support at Beta Foods", "Jo Park", "Head of Support", "Beta Foods", ""), ("Jo Park | Acme", "Jo Park", "", "Acme", ""),
    ("Jo Park (Acme)", "Jo Park", "", "Acme", ""), ("3. Jo Park, Acme", "Jo Park", "", "Acme", ""), ("• Jo Park <jo@acme.com>", "Jo Park", "", "", "jo@acme.com"), ("Jo Park, Acme, jo@gmail.com", "Jo Park", "", "Acme", ""),
    ("acme.com", "", "", "", "acme.com"), ("Freshworks", "", "", "Freshworks", ""), ("Kotak Mahindra Bank", "", "", "Kotak Mahindra Bank", ""), ("Jo Park", "Jo Park", "", "", ""),
    ("Jo Park - VP, Customer Success - Beta Inc", "Jo Park", "VP, Customer Success", "Beta Inc", ""), ("Jo Park\tCMO\tAcme\tacme.com", "Jo Park", "CMO", "Acme", "acme.com")])
def test_a_line_is_read_however_it_is_written(line, name, role, company, website):
    r = bulk.read(line)[0]
    assert (r["name"], r["role"], r["company"], r["website"]) == (name, role, company, website)


def test_columns_can_be_in_any_order():
    r = bulk.read('Company,Email,Last Name,First Name,Notes\r\n"Acme, Inc.",jo@acme.com,Park,Jo,"Met at\na fair"\r\n,,,,\r\n')
    assert r == [{"line": 2, "name": "Jo Park", "role": "", "company": "Acme, Inc.", "website": "jo@acme.com", "note": "Met at\na fair"}]


def test_problems_show_before_anything_is_looked_up(web, world):
    web.post("/api/contacts", json={"name": "Al Reed", "company": "Beta", "status": "do_not_contact"})
    web.post("/api/contacts", json={"name": "", "company": "Gamma", "status": "customer"})
    r = check(web, "Jo Park, Acme\nJO PARK, acme\nAl Reed, Beta\nSam Lee, Gamma\nMadonna, CEO, Delta\nhttps://linkedin.com/in/someone\nDelta")["rows"]
    assert [x["state"] for x in r] == ["ok", "bad", "bad", "warn", "bad", "bad", "ok"]
    assert "same as line 1" in r[1]["why"] and "asked not to be contacted" in r[2]["why"] and "customer" in r[3]["why"] and "LinkedIn" in r[5]["why"] and "suggest" in r[6]["why"]
    assert not world["asked"] and not world["opened"] and not web.get("/api/runs").json()


def test_junk_lists_never_break_it(web, world):
    for t in ["\0\0\0", '"', '"unclosed\nJo Park, Acme', ",,,,\n,,,", "🙂" * 50, "x" * 5000, "a,b\n" * 150, "=cmd()|x,Acme"]:
        assert web.post("/api/bulk/check", json={"text": t}).status_code in (200, 422), t[:20]
    assert web.post("/api/bulk/check", json={"text": ""}).status_code == 422
    assert web.post("/api/bulk/check", json={"text": "Jo Park, Acme\n" * 201}).status_code == 422


def test_a_whole_list_runs_and_downloads(web, world):
    set_up(world)
    rows = check(web, "Jo Park, Chief Marketing Officer, Acme, acme.com")["rows"]
    made = run(web, rows, title="First list").json()
    r = done(web, made["id"])
    assert [x["status"] for x in r] == ["ready"] and r[0]["hook"]["points"] >= 60
    lists = web.get("/api/bulk").json()["lists"]
    assert (lists[0]["title"], lists[0]["total"], lists[0]["waiting"]) == ("First list", 1, 1)
    sheet = web.get(f"/api/bulk/{made['id']}/results.csv").text
    assert "Ready to review" in sheet and "You said" not in sheet  # Only approved words leave the app.
    web.post(f"/api/runs/{r[0]['id']}/approve", json={})
    text = " ".join(s["text"] for s in web.get(f"/api/runs/{r[0]['id']}").json()["drafts"]["email"]["sentences"]) if "email" in web.get(f"/api/runs/{r[0]['id']}").json()["drafts"] else ""
    assert "Approved" in web.get(f"/api/bulk/{made['id']}/results.csv").text and text[:30] in web.get(f"/api/bulk/{made['id']}/results.csv").text
    assert check(web, "Jo Park, Acme")["rows"][0]["state"] == "warn"


def test_check_the_people_first_and_write_later(web, world):
    set_up(world)
    made = run(web, check(web, "Jo Park, Chief Marketing Officer, Acme, acme.com")["rows"], only_person=True).json()
    r = done(web, made["id"])
    assert r[0]["status"] == "found" and not any('"title": "ResearchRead"' in s for s, _ in world["prompts"])
    assert web.post(f"/api/bulk/{made['id']}/write").json()["changed"] == 1
    assert done(web, made["id"])[0]["status"] == "ready"


def test_pause_and_carry_on(web, world, monkeypatch):
    monkeypatch.setattr(config, "HELD", True)  # Nothing starts by itself, so all of them wait.
    set_up(world)
    made = run(web, check(web, "Jo Park, Chief Marketing Officer, Acme, acme.com\nSam Lee, Beta")["rows"]).json()
    assert len(web.get("/api/open").json()["open"]) == 2
    assert web.post(f"/api/bulk/{made['id']}/pause").json()["changed"] == 2 and web.get("/api/open").json()["open"] == []
    rid = web.get(f"/api/bulk/{made['id']}").json()["runs"][0]["id"]
    assert web.post(f"/api/runs/{rid}/work").json() == {"worked": False}
    assert web.post(f"/api/runs/{rid}/retry", json={}).status_code == 422
    assert web.post(f"/api/runs/{rid}/carry", json={}).status_code == 200
    assert web.post(f"/api/runs/{rid}/work").json() == {"worked": True} and settle(web, rid)["status"] == "ready"
    assert web.post(f"/api/bulk/{made['id']}/carry").json()["changed"] == 1


def test_a_list_never_goes_over_the_limit(web, world, monkeypatch):
    monkeypatch.setattr(config, "DESK_LIVE_RUNS", 1)
    rows = check(web, "Jo Park, Acme\nSam Lee, Beta")
    assert rows["left"] == 1 and run(web, rows["rows"]).status_code == 429 and not web.get("/api/runs").json()


def test_only_failed_ones_are_tried_again(web, world):
    set_up(world, IdentityRead=[ValueError("down")])
    world["found"]["Jo Park"] = world["found"].get("Jo Park", [])
    made = run(web, check(web, "Jo Park, Chief Marketing Officer, Acme, acme.com")["rows"]).json()
    first = done(web, made["id"])[0]
    assert first["status"] == "failed"
    set_up(world)
    assert web.post(f"/api/bulk/{made['id']}/retry").json()["changed"] == 1 and done(web, made["id"])[0]["status"] == "ready"


def test_a_warning_that_was_ticked_is_a_decision(web, world):
    set_up(world)
    web.post("/api/contacts", json={"name": "", "company": "Acme", "status": "customer"})
    made = run(web, check(web, "Jo Park, Chief Marketing Officer, Acme, acme.com")["rows"]).json()
    assert done(web, made["id"])[0]["status"] == "ready"


def test_the_sample_list_costs_nothing(web):
    r = check(web, bulk.SAMPLE, sample=True)
    assert [x["state"] for x in r["rows"]] == ["ok"] * 6 + ["bad", "bad"] and all(x["case"] for x in r["rows"][:7])
    made = run(web, r["rows"], title="Sample").json()
    assert made["started"] == 6 and sorted(x["status"] for x in done(web, made["id"])) == ["held", "question", "ready", "ready", "ready", "ready"]
    assert db.live_today() == 0 or web.get("/api/stats").json()["live"] == 0


def test_a_list_opens_only_on_its_own_desk(web, world):
    made = run(web, check(web, bulk.SAMPLE, sample=True)["rows"]).json()
    done(web, made["id"])
    web.cookies.clear()
    assert web.get(f"/api/bulk/{made['id']}").status_code == 404 and web.post(f"/api/bulk/{made['id']}/pause").status_code == 404
    assert web.get("/api/bulk/%25%25%25%25").status_code == 404

import asyncio

import pytest
from fastapi.testclient import TestClient

from app import cases, config
from app.main import app
from app.sources import net
from tests.conftest import H, settle


@pytest.mark.parametrize("case,status", [("their_words", "ready"), ("left", "question"), ("earlier_job", "ready"), ("bad_news", "ready"), ("quiet", "ready"), ("same_name", "question"), ("nothing", "held"), ("opted_out", "stopped")])
def test_every_saved_example_ends_as_promised(web, case, status):
    r = settle(web, web.post("/api/runs", json={"case": case}).json()["id"])
    assert r["status"] == status, r["headline"]
    for d in r["drafts"].values():
        assert all(c["ok"] for c in d["checks"]), [c for c in d["checks"] if not c["ok"]]


def test_bad_news_needs_a_second_look(web):
    r = settle(web, web.post("/api/runs", json={"case": "bad_news"}).json()["id"])
    assert web.post(f"/api/runs/{r['id']}/approve", json={}).status_code == 422
    assert web.post(f"/api/runs/{r['id']}/approve", json={"value": "read"}).json()["status"] == "approved"


def test_the_replacement_runs(web):
    r = settle(web, web.post("/api/runs", json={"case": "left"}).json()["id"])
    n = web.post(f"/api/runs/{r['id']}/answer", json={"option": "replace"}).json()["id"]
    assert settle(web, n)["prospect"]["name"] == "Kady Srinivasan"


def test_every_channel_of_an_example(web):
    r = settle(web, web.post("/api/runs", json={"case": "bad_news"}).json()["id"])
    for ch in ("li_note", "li_message", "followup", "call"):
        web.post(f"/api/runs/{r['id']}/write", json={"channel": ch})
        d = settle(web, r["id"])["drafts"][ch]
        assert all(c["ok"] for c in d["checks"]), (ch, [c for c in d["checks"] if not c["ok"]])
    assert d["hook"] == "H2"


def test_runs_belong_to_one_browser(web):
    rid = web.post("/api/runs", json={"case": "opted_out"}).json()["id"]
    with TestClient(app, headers=H) as other:
        assert other.get(f"/api/runs/{rid}").status_code == 404


def test_requests_from_other_sites_are_refused(web):
    assert TestClient(app).post("/api/runs", json={"case": "nothing"}).status_code == 403


@pytest.mark.parametrize("p,part", [({"name": "Jo Park"}, "website"), ({"role": "CMO"}, "name or a company"), ({"name": "Jo", "website": "acme.com"}, "first and last"), ({"name": "Jo Park", "website": "not a site"}, "website")])
def test_the_form_says_what_is_missing(web, p, part):
    r = web.post("/api/runs", json={"prospect": p})
    assert r.status_code == 422 and part in r.json()["detail"]


def test_csv(web, world):
    world["ai"]["IdentityRead"] = [{"claims": []}]
    r = web.post("/api/runs/csv", json={"text": "Name,Title,Company,Website\nJo Park,CMO,Acme,acme.com\nJo Park,CMO,Acme,acme.com\nNo Site,CEO,Beta,\n"}).json()
    assert len(r["started"]) == 2 and len(r["skipped"]) == 1  # A missing website is fine now. A repeat isn't.


def test_daily_limit(web, world, monkeypatch):
    monkeypatch.setattr(config, "DAILY_LIVE_RUNS", 0)
    r = web.post("/api/runs", json={"prospect": {"name": "Jo Park", "website": "acme.com"}})
    assert r.status_code == 429 and web.post("/api/runs", json={"case": "nothing"}).status_code == 200


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost:80/", "http://169.254.169.254/latest", "http://10.0.0.5/", "http://[::1]/", "file:///etc/passwd", "http://example.com:8080/", "http://user@example.com/"])
def test_only_the_public_web_is_opened(url):
    with pytest.raises(net.Refused):
        asyncio.run(net.public(url))


def test_what_you_sell(web):
    s = web.put("/api/seller", json={"company": "Tidy", "sender": "Mo", "one_line": "Tidy sorts invoices.", "problems": [{"id": "x", "name": "Late invoices", "functions": ["finance", "nonsense"], "signals": ["late", ""]}], "weights": {"enough": 9000, "fit": {"names_it": "abc"}}}).json()
    assert s["company"] == "Tidy" and s["problems"][0]["functions"] == ["finance"] and s["weights"]["enough"] == 100 and s["weights"]["fit"]["names_it"] == 30
    assert web.put("/api/seller", json={"reset": True}).json()["company"] == "Loopback"


def test_saved_quotes_from_real_pages_stay_short():
    for c in cases.CASES.values():
        if not c["made_up"]:
            for f in (c["ai"].get("research") or {"findings": []})["findings"]:
                assert len(f["quote"].split()) < 15

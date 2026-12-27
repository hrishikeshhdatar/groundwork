"""Logic errors found in a review of the live site, 28 December 2026. One test each."""
import pytest

from app.rules import drafts, text
from app.steps import identity, research
from tests.conftest import ago, settle
from tests.test_attacks import CTX
from tests.test_live import COLD, DRAFT, FOUND, NEWS, set_up, start
from tests.test_who import A, ACME, go
from tests.test_who import ready as people

TWO = {**DRAFT, "sentences": [{**DRAFT["sentences"][0]}, *DRAFT["sentences"][1:]]}


def second(world):
    """A run with two good hooks, so there can be a follow-up."""
    page = NEWS["text"] + " “We now ask our own customers what we got wrong before every launch,” Park says."
    set_up(world, ResearchRead=[{"findings": [FOUND, {**FOUND, "quote": "We now ask our own customers what we got wrong before every launch", "headline": "Asks customers first", "problem_words": "customers what we got wrong"}]}],
           DraftWritten=[DRAFT, {"subject": "before each launch", "sentences": [{"text": "You said you now ask your own customers what you got wrong before every launch.", "source": "H2"},
                                                                              {"text": "Loopback reads open-ended feedback from customers and turns it into a ranked list of what to fix first.", "source": "S1"}, {"text": "Who reads the answers?", "source": None}]}])
    world["found"]["Jo Park"] = [{**NEWS, "text": page}]


def test_looking_at_another_message_does_not_undo_an_approval(web, world):
    second(world)
    r = start(web)
    rid = r["id"]
    web.post(f"/api/runs/{rid}/write", json={"channel": "followup"})
    assert settle(web, rid)["status"] == "ready"
    web.post(f"/api/runs/{rid}/write", json={"channel": "email"})
    assert web.post(f"/api/runs/{rid}/approve", json={}).json()["status"] == "approved"
    web.post(f"/api/runs/{rid}/write", json={"channel": "followup"})
    assert web.get(f"/api/runs/{rid}").json()["status"] == "ready" and web.get("/api/stats").json()["approved"] == 1
    web.post(f"/api/runs/{rid}/write", json={"channel": "email"})
    assert web.get(f"/api/runs/{rid}").json()["status"] == "approved"
    web.post(f"/api/runs/{rid}/write", json={"channel": "followup"})
    web.post(f"/api/runs/{rid}/approve", json={})
    assert web.get("/api/export.csv").text.count("Jo Park") == 2


def test_an_approved_message_cannot_change_by_accident(web, world):
    second(world)
    rid = start(web)["id"]
    web.post(f"/api/runs/{rid}/approve", json={})
    assert web.post(f"/api/runs/{rid}/edit", json={"text": "Something else entirely."}).status_code == 422
    assert web.post(f"/api/runs/{rid}/pick", json={"option": "H2"}).status_code == 422
    assert web.post(f"/api/runs/{rid}/write", json={"channel": "email", "text": "shorter"}).status_code == 422
    assert web.post(f"/api/runs/{rid}/reopen", json={}).json()["status"] == "ready"
    assert web.get("/api/stats").json()["approved"] == 0


def test_a_turned_down_run_cannot_be_approved(web, world):
    set_up(world)
    rid = start(web)["id"]
    web.post(f"/api/runs/{rid}/reject", json={})
    assert web.post(f"/api/runs/{rid}/approve", json={}).status_code == 422


@pytest.mark.parametrize("page,who", [
    ("“We cut tickets by half this year,” says Raj Patel, who runs support.", "Raj Patel"), ("Raj Patel, head of support, said: “We cut tickets by half this year.”", "Raj Patel"),
    ("“We cut tickets by half this year,” Patel said.", "Patel"), ("Raj Patel: “We cut tickets by half this year.”", "Raj Patel"), ("“We cut tickets by half this year,” she says.", None), ("We cut tickets by half this year.", None)])
def test_who_said_it(page, who):
    assert text.speaker("We cut tickets by half this year", page) == who


def test_someone_elses_words_are_not_theirs(web, world):
    set_up(world, ResearchRead=[{"findings": [{**FOUND, "quote": "We kept losing customers because nobody read their feedback"}]}])
    world["found"]["Jo Park"] = [{**NEWS, "text": "Jo Park, Chief Marketing Officer at Acme, was on the panel. “We kept losing customers because nobody read their feedback,” says Raj Patel of Beta. Park agreed."}]
    r = start(web)
    assert r["status"] == "held" and "Raj Patel" in r["hooks"][0]["failed"]["why"]


def test_a_long_quote_is_cut_to_one_sentence():
    q = "“At a certain scale, the challenge is no longer defining employee experience, it's operationalizing it,” says Park, chief people officer at Acme. “We reached a point where the existing model was no longer sustainable, and we had to rethink how work flows.”"
    s = text.tighten(q, ["no longer sustainable"])
    assert s.startswith("We reached a point") and "says" not in s and text.on_page(s, q)
    assert text.tighten("We read every ticket.", []) == "We read every ticket."


def test_their_words_have_to_be_credited():
    s = [{"text": "Sending the same requests every week, about 40 countries deep.", "source": "H1"}, {"text": "Do they still come in every week?", "source": None}]
    ok = [{"text": "You said you were sending the same requests every week.", "source": "H1"}, s[1]]
    bad = lambda x: any(c["key"] == "credit" and not c["ok"] for c in drafts.check("li_message", "", x, CTX))
    assert bad(s) and not bad(ok)


def test_one_persons_jobs_are_one_choice(web, world):
    page = "Jo Park, Chief Marketing Officer at Acme, was at Beta Stores and Gamma Foods before."
    people(world, [A, {"doc": "W1", "company": "Beta Stores", "role": "Buyer", "now": False, "quote": "was at Beta Stores and Gamma Foods before"}, {"doc": "W1", "company": "Gamma Foods", "role": "", "now": False, "quote": "was at Beta Stores and Gamma Foods before"}],
           [{**ACME, "text": page + " “We kept selling to the wrong audience for a year,” Park says."}])
    o = [x for x in go(web)["question"]["options"] if x["id"].startswith("who")]
    assert len(o) == 1 and o[0]["company"] == "Acme" and "Beta Stores (earlier)" in o[0]["detail"]
    assert go(web, company="Acme")["question"] is None or "already" in go(web, company="Acme")["headline"]


def test_several_fresh_sources_outweigh_a_short_team_page():
    claim = lambda n, days: {"doc": f"P{n}", "status": "works_there", "independent": True, "date": ago(days), "role": "CFO", "publisher": f"Paper {n}", "since": None, "private_reason": False}
    from datetime import date
    team = {"url": "https://acme.com/board", "html": "", "text": "", "code": ""}
    p = {"name": "Jo Park", "role": "CFO", "company": "Acme"}
    board = [{"name": "Lee Wong", "role": "Chair"}, {"name": "Sam Dole", "role": "Director"}]
    identity_only = lambda cs: identity.decide(p, None if not team else team, board, cs, None, date.today())["verdict"]
    import unittest.mock as m
    with m.patch.object(identity.pages, "only_in_code", return_value=False):
        assert identity_only([claim(1, 20), claim(2, 60), claim(3, 300)]) == "confirmed"
        assert identity_only([claim(1, 300), claim(2, 320), claim(3, 340)]) == "unclear"


def test_old_bad_news_is_not_recent_bad_news(web, world):
    set_up(world, ResearchRead=[{"findings": [{**FOUND, "quote": "Acme cut 200 jobs across its offices", "kind": "their_company", "headline": "Cut 200 jobs", "sensitive": "job_cuts", "problem_id": "none"}]}])
    world["found"]["Acme news"] = [{"url": "https://paper.com/cuts", "title": "Acme cuts jobs", "text": "Acme cut 200 jobs across its offices, the company said in a statement on Monday.", "publisher": "The Paper", "day": ago(700)}]
    r = start(web)
    assert r["status"] == "held" and "Not a good time" not in r["headline"] and not r["care"]


def test_a_follow_up_brings_a_new_fact(web, world):
    set_up(world, ResearchRead=[{"findings": [FOUND, {**FOUND, "quote": "kept selling to the wrong audience for a year", "headline": "Same thing again"}]}])
    assert start(web)["followup"] is False


def test_another_company_with_the_same_everyday_name():
    person = {"name": "Jo Park", "company": "Mercury", "website": "mercury.com", "functions": ["marketing"], "role": "CMO", "since": None}
    f = {**FOUND, "quote": "Mercury customers complained that their feedback was ignored", "kind": "their_company", "sensitive": "none", "earlier_job": False, "years_ago": False, "functions": ["marketing"]}
    d = {"kind": "article", "url": "https://boats.com/x", "title": "Mercury engines recall", "text": f["quote"] + " after the summer.", "date": ago(10), "publisher": "Boats"}
    from datetime import date

    from app import seller
    gate = lambda d: research.judge([f], {"D1": d}, person, seller.clean({}), date.today())[0]["failed"]
    assert "another company" in gate(d)["why"]
    assert (gate({**d, "text": d["text"] + " More at mercury.com."}) or {}).get("gate") != "who"


@pytest.mark.parametrize("typed,name,company,site", [
    ({"name": "Park, Jo", "company": "Acme"}, "Jo Park", "Acme", ""), ({"name": "jo park", "company": "Acme"}, "Jo Park", "Acme", ""), ({"name": "JO PARK-LEE", "company": "Acme"}, "Jo Park-Lee", "Acme", ""),
    ({"name": "Jo Park", "company": "acme.com"}, "Jo Park", "Acme", "acme.com"), ({"name": "Jo Park, PhD", "company": "Acme"}, "Jo Park, PhD", "Acme", ""), ({"name": "Jo McDonald", "company": "Acme"}, "Jo McDonald", "Acme", "")])
def test_how_people_really_type(typed, name, company, site, monkeypatch):
    from app import config, main
    monkeypatch.setattr(config, "HAS_SEARCH", True)
    monkeypatch.setattr(config, "HAS_AI", True)
    p = main.clean_prospect(main.Prospect(**typed))
    assert (p["name"], p["company"], p["website"]) == (name, company, site)


def test_an_empty_dashboard_can_be_filled_once(web):
    assert web.post("/api/runs/examples").json()["started"] == 8
    runs = web.get("/api/runs").json()
    assert len(runs) == 8
    done = [settle(web, r["id"]) for r in runs]
    assert sorted(r["status"] for r in done) == ["held", "question", "question", "ready", "ready", "ready", "ready", "stopped"] and all(r["ai"] != "live" for r in done)
    assert web.post("/api/runs/examples").status_code == 422


def test_a_finding_filed_under_the_wrong_page_gets_the_right_date(web, world):
    cuts = {"url": "https://paper.com/launch", "title": "Acme opens in Spain", "text": "Acme now collects customer feedback in nine languages from its new Madrid office.", "publisher": "The Paper", "day": ago(300)}
    set_up(world, ResearchRead=[{"findings": [{**FOUND, "doc": "D1", "quote": "Acme now collects customer feedback in nine languages", "kind": "their_company", "headline": "Nine languages", "problem_words": "customer feedback"}]}])
    world["found"]["Acme news"] = [cuts]
    h = start(web)["hooks"][0]
    assert h["url"].endswith("/launch") and h["date"] == ago(300)


def test_invented_bad_news_does_not_trigger_the_warning(web, world):
    set_up(world, ResearchRead=[{"findings": [FOUND, {**FOUND, "quote": "Acme will lay off a thousand people next week", "kind": "their_company", "sensitive": "job_cuts"}]}])
    assert start(web)["care"] is None


def test_opting_out_nobody_does_not_block_a_company(web, world):
    people(world, [])
    rid = web.post("/api/runs", json={"prospect": {"company": "Acme"}}).json()["id"]
    settle(web, rid)
    assert web.post(f"/api/runs/{rid}/optout", json={}).status_code == 422
    assert web.get("/api/contacts").json() == [] or all(c["name"] for c in web.get("/api/contacts").json() if c["company"] == "Acme")

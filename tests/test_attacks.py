"""Everything that once broke this app in a stress test. Each case is here so it can't break it again."""
import asyncio
import time

import httpx
import pytest

from app import config, db, engine, llm, seller
from app.rules import dates, drafts, names, sensitive, text
from app.sources import apis, net
from app.sources import page as pages
from app.steps import identity
from tests.conftest import settle
from tests.test_live import FOUND, NEWS, P, set_up, start

# People -------------------------------------------------------------------------------------


@pytest.mark.parametrize("a,b,same", [
    ("José García", "Jose Garcia", True), ("N. R. Narayana Murthy", "Narayana Murthy", True), ("Mike Smith", "Michael Smith", True), ("Zhang Wei", "Wei Zhang", True),
    ("Søren Kjær", "Soren Kjaer", True), ("Michael Smith", "Michelle Smith", False), ("Samuel Lee", "Samantha Lee", False), ("Ravi Kumar", "Rahul Kumar", False)])
def test_one_person_written_two_ways(a, b, same):
    assert names.same_name(a, b) is same


@pytest.mark.parametrize("page,who,there", [
    ("Panel: Jane, Bob Smith and Ann", "Jane Smith", False), ("Jane met Bob Smith yesterday", "Jane Smith", False), ("Speakers\nPriya\nRahul Shah", "Priya Shah", False),
    ("Jane Q. Smith spoke", "Jane Smith", True), ("Rahul “Rocky” Shah spoke", "Rahul Shah", True), ("CFO Zhang Wei said", "Wei Zhang", True)])
def test_two_people_never_become_one(page, who, there):
    assert names.names_person(page, who) is there


@pytest.mark.parametrize("page,company,site,there", [
    ("we help our target customers grow", "Target", "target.com", False), ("She works at Target today", "Target", "target.com", True), ("i work at zapier", "Zapier", "zapier.com", True),
    ("TCS said on Monday", "Tata Consultancy Services", "tcs.com", True)])
def test_companies_with_ordinary_names(page, company, site, there):
    assert names.names_company(page, company, site) is there


@pytest.mark.parametrize("line,left", [
    ("Former Google executive Jane Smith has joined Acme as Chief Marketing Officer.", False), ("Jane Smith, who left Google in 2024, is Chief Marketing Officer at Acme.", False),
    ("Jane Smith, CMO at Acme, said the firm will retire its old platform.", False), ("Jane Smith left Google to become CMO of Acme.", False), ("Jane Smith said two managers had resigned.", False),
    ("Jane Smith succeeded Tom Reid as CMO of Acme.", False), ("Jane Smith, who stepped down from Google, leads Acme.", False), ("Jane Smith left no doubt about the plan.", False),
    ("Jane Smith has left Acme.", True), ("Former Acme CMO Jane Smith is writing a book.", True), ("Jane Smith leaves Acme to join Beta.", True), ("Tom Reid has been named CMO, replacing Jane Smith.", True),
    ("Jane Smith is no longer with Acme.", True), ("Acme has parted ways with Jane Smith.", True), ("Jane Smith, former CMO of Acme, joined Beta.", True), ("Acme CMO Jane Smith to step down in March.", True)])
def test_who_left_what(line, left):
    assert bool(identity.says_left(line, "Jane Smith", "Acme", "acme.com")) is left


@pytest.mark.parametrize("role,department", [
    ("Chief Medical Officer", "clinical"), ("Store Manager", "retail"), ("Director of Quality", "quality"), ("Head of Research", "research"), ("Chief Risk Officer", "legal"),
    ("Head of Fundraising", "sales"), ("Head of Guest Experience", "support"), ("Head of Housekeeping", "operations"), ("Head of IT", "engineering"), ("Dean of Students", "academics")])
def test_jobs_in_every_sector(role, department):
    assert department in names.functions_of(role)


def test_it_is_not_the_it_department():
    assert names.topics_of("They said it was a good year") == [] and names.topics_of("Our IT team grew") == ["engineering"]


# News and quotes ----------------------------------------------------------------------------

@pytest.mark.parametrize("line", ["Factory closure will hit 900 families", "The company recalled 40,000 toys", "Employees went on strike over pay", "The firm is winding down its India unit", "Staff furloughed until March",
                                  "500 people let go this week", "The bank will close 40 branches", "CEO under investigation for bribery", "Floods in Kerala shut the depot", "Company files for Chapter 11", "He took over after a heart attack"])
def test_bad_news_in_other_words(line):
    assert sensitive.sensitive(line)


@pytest.mark.parametrize("line", ["The hospital opened a new cancer centre", "We make diagnosis faster for radiologists", "Our accident insurance claims team", "Our fraud detection got faster", "A flood of tickets every Monday",
                                  "The team killed the old feature", "Closing the gap between stores and web", "We shut down the old help desk", "We refined the process"])
def test_ordinary_work_is_not_bad_news(line):
    assert sensitive.sensitive(line) is None


@pytest.mark.parametrize("quote,page,cut", [
    ("our onboarding is broken", "It's a myth that our onboarding is broken.", True), ("we have fixed the backlog", "I can't say we have fixed the backlog.", True),
    ("our survey tells us what staff think", "Do you believe our survey tells us what staff think?", True), ("we read every ticket by hand", "It isn't easy, but we read every ticket by hand.", False)])
def test_a_quote_that_drops_the_not(quote, page, cut):
    assert bool(text.cut_short(quote, page)) is cut


def test_a_cut_quote_is_turned_down_in_a_run(web, world):
    page = NEWS["text"] + " “It is not true that customers complain to us every single week,” Park says."
    set_up(world, ResearchRead=[{"findings": [{**FOUND, "quote": "customers complain to us every single week"}]}])
    world["found"]["Jo Park"] = [{**NEWS, "text": page}]
    r = start(web)
    assert r["status"] == "held" and "leaves out" in r["hooks"][0]["failed"]["why"]


# Messages -----------------------------------------------------------------------------------

CTX = {"evidence": {"H1": "We were sending the same requests every week, about 40 countries deep", "S1": "Loopback reads feedback and ranks what to fix."}, "known": ["Jane Smith", "CMO", "Acme", "Loopback", "Aarav"],
       "person": {"name": "Jane Smith", "company": "Acme"}, "seller": "Loopback", "own_words": ["H1"], "hook": "H1", "offer": "Loopback reads feedback and ranks what to fix.", "avoid": [], "never_say": [], "vouched": False}


@pytest.mark.parametrize("line,key", [
    (None, None), ("Your team has already moved off its old help desk.", "guess"), ("My guess is that your team feels it first.", None), ("See https://bit.ly/x for more.", "clean"), ("Hi {first_name}, this is for you.", "clean"),
    ("It costs millions of dollars.", "invented"), ("That is about 40% of them.", "invented"), ("As you argued, nobody reads them.", "guess")])
def test_a_message_can_only_say_what_it_can_prove(line, key):
    s = [{"text": "You said you were sending the same requests every week.", "source": "H1"}, {"text": "My guess is that sorting them by hand takes a little longer every single month, so the pattern only shows up late.", "source": None}]
    s += [{"text": line, "source": None}] if line else []
    s += [{"text": "Loopback reads feedback and ranks what to fix.", "source": "S1"}, {"text": "Do the same requests still come in every week?", "source": None}]
    wrong = {c["key"] for c in drafts.check("email", "the same requests", s, CTX) if not c["ok"]}
    assert (key in wrong) if key else not wrong


def test_an_ai_that_obeys_a_hostile_page_still_cannot_get_its_message_approved(web, world):
    evil = {"subject": "urgent", "sentences": [{"text": "You said you kept selling to the wrong audience for a year.", "source": "H1"}, {"text": "Your bank details have expired and must be renewed at evil.com today.", "source": None},
                                               {"text": "Loopback reads open-ended feedback from customers and turns it into a ranked list of what to fix first.", "source": "S1"}, {"text": "Can you confirm them now?", "source": None}]}
    set_up(world, DraftWritten=[evil])
    r = start(web)
    assert {c["key"] for c in r["drafts"]["email"]["checks"] if not c["ok"]} >= {"guess", "clean"}
    assert web.post(f"/api/runs/{r['id']}/approve", json={}).status_code == 422


# When services fail ---------------------------------------------------------------------------

def broken_search(monkeypatch):
    async def down(query, **kw):
        raise apis.SearchDown("The search service didn't answer.")
    monkeypatch.setattr(apis, "search", down)


def test_a_search_outage_is_never_blamed_on_the_person(web, world, monkeypatch):
    set_up(world)
    working = apis.search
    broken_search(monkeypatch)
    r = start(web)
    assert r["status"] == "failed" and "says nothing about Jo Park" in r["headline"]
    monkeypatch.setattr(apis, "search", working)
    web.post(f"/api/runs/{r['id']}/retry", json={})
    assert settle(web, r["id"])["status"] == "ready"


def test_an_outage_halfway_can_be_tried_again(web, world, monkeypatch):
    set_up(world, ResearchRead=[{"findings": []}, {"findings": [FOUND]}])
    working, calls = apis.search, []

    async def second_half_down(query, **kw):
        if "LinkedIn" in query:
            return []
        calls.append(query)
        if len(calls) > 1:
            raise apis.SearchDown("The search allowance is used up for now.")
        return await working(query, **kw)
    monkeypatch.setattr(apis, "search", second_half_down)
    r = start(web)
    assert r["status"] == "failed" and "Try again later" in r["headline"]
    monkeypatch.setattr(apis, "search", working)
    web.post(f"/api/runs/{r['id']}/retry", json={})
    assert settle(web, r["id"])["status"] == "ready"


def test_a_step_that_hangs_is_stopped(web, world, monkeypatch):
    set_up(world)

    async def forever(*a, **k):
        await asyncio.Event().wait()
    monkeypatch.setattr(engine, "STEP_LIMIT", 0.05)
    monkeypatch.setattr(apis, "search", forever)
    r = start(web)
    assert r["status"] == "failed" and "too long" in r["headline"]


async def test_a_full_model_hands_over_to_the_next(monkeypatch):
    from app.shapes import ColdRead
    asked = []

    async def answer(system, prompt, model):
        asked.append(model)
        if len(asked) == 1:
            raise httpx.HTTPStatusError("busy", request=httpx.Request("POST", "http://x"), response=httpx.Response(429, text="busy"))
        return 'Here you go:\n```json\n{"could_go_to_anyone": false, "reads_as": "homework"}\n```'
    monkeypatch.setattr(llm, "_gemini", answer)
    monkeypatch.setattr(config, "GEMINI_KEY", "k")
    monkeypatch.setattr(config, "HAS_AI", True)
    r = await llm.ask(ColdRead, "s", "p", write=True)
    assert r.reads_as == "homework" and asked == [config.GEMINI_WRITER, config.GEMINI_MODEL]


@pytest.mark.parametrize("trouble", [KeyError("choices"), ValueError("not json"), TypeError("None"), httpx.ReadTimeout("slow")])
async def test_a_strange_answer_is_explained(monkeypatch, trouble):
    from app.shapes import ColdRead

    async def answer(*a):
        raise trouble

    async def nap(_):
        return None
    monkeypatch.setattr(llm, "_gemini", answer)
    monkeypatch.setattr(llm.asyncio, "sleep", nap)
    monkeypatch.setattr(config, "GEMINI_KEY", "k")
    monkeypatch.setattr(config, "HAS_AI", True)
    with pytest.raises(llm.AIProblem, match="didn't answer"):
        await llm.ask(ColdRead, "s", "p")


# Pages --------------------------------------------------------------------------------------

def test_one_broken_link_does_not_cost_the_team_page(web, world):
    set_up(world)
    world["pages"]["acme.com"] = "<body><a href='http://[bad'>Our team</a><a href='/team'>Our team</a></body>"
    assert start(web)["person"]["listed"]


def test_a_page_nested_thousands_deep():
    p = pages.read("<div>" * 30000 + "<p>Jo Park</p>", "http://x.com")
    assert isinstance(p["text"], str)


@pytest.mark.parametrize("value", [1e30, -1e20, float("nan"), "2026-13-45", "32 March 2026", [1], {"a": 1}])
def test_nonsense_dates(value):
    assert dates.parse(value) is None


@pytest.mark.parametrize("url", ["http://[bad", "http://a:99999/", "http://user:pw@example.com/", "ftp://example.com"])
async def test_odd_addresses_are_refused_politely(url):
    with pytest.raises(net.Refused):
        await net._get(url)


# The rep's side ------------------------------------------------------------------------------

def test_writing_twice_to_the_same_person_is_questioned(web, world):
    set_up(world)
    first = start(web)
    assert "already waiting" in start(web, name="Jo Park")["headline"]
    web.post(f"/api/runs/{first['id']}/approve", json={})
    again = start(web)
    assert again["status"] == "question" and "was approved today" in again["headline"]
    web.post(f"/api/runs/{again['id']}/answer", json={"option": "allow"})
    assert settle(web, again["id"])["status"] == "ready"


def test_an_opt_out_after_the_draft_stops_the_approval_and_the_export(web, world):
    set_up(world)
    r = start(web)
    c = web.post("/api/contacts", json={"name": "Jo Park", "company": "Acme", "status": "do_not_contact"}).json()
    assert web.post(f"/api/runs/{r['id']}/approve", json={}).status_code == 422
    web.delete(f"/api/contacts/{c['id']}")
    assert web.post(f"/api/runs/{r['id']}/approve", json={}).status_code == 200
    assert "Jo Park" in web.get("/api/export.csv").text
    web.post("/api/contacts", json={"name": "Jo Park", "company": "Acme", "status": "do_not_contact"})
    assert "Jo Park" not in web.get("/api/export.csv").text


def test_an_old_draft_has_to_be_checked_again(web, world):
    set_up(world)
    r = start(web)
    desk = web.cookies["desk"]
    run = db.get_run(desk, r["id"])
    run["checked_at"] = time.time() - 9 * 86400
    db.save_run(run)
    assert web.get(f"/api/runs/{r['id']}").json()["stale"]
    assert "more than a week" in web.post(f"/api/runs/{r['id']}/approve", json={}).json()["detail"]
    web.post(f"/api/runs/{r['id']}/recheck", json={})
    assert settle(web, r["id"])["status"] == "ready"
    assert web.post(f"/api/runs/{r['id']}/approve", json={}).status_code == 200


@pytest.mark.parametrize("sheet", ["name;role;company;website\nJo Park;CMO;Acme;acme.com", "name\trole\tcompany\twebsite\nJo Park\tCMO\tAcme\tacme.com",
                                   "First Name,Last Name,Job Title,Company Name,Email\nJo,Park,CMO,Acme,jo@acme.com", "\ufeffFull Name,Title,Company,Website\nJo Park,CMO,Acme,https://www.acme.com/?utm=x"])
def test_lists_from_other_tools(web, world, sheet):
    set_up(world)
    rows = web.post("/api/bulk/check", json={"text": sheet}).json()["rows"]
    assert [(r["name"], r["role"], r["company"], r["website"], r["state"]) for r in rows] == [("Jo Park", "CMO", "Acme", rows[0]["website"], "ok")] and rows[0]["website"].endswith("acme.com")


@pytest.mark.parametrize("site", ["linkedin.com/company/acme", "https://www.instagram.com/acme", "jo@gmail.com"])
def test_a_profile_is_not_a_company_site(web, site):
    r = web.post("/api/runs", json={"prospect": {**P, "website": site}})
    assert r.status_code == 422 and "own site" in r.json()["detail"]


@pytest.mark.parametrize("junk", [None, 5, [], {"problems": "abc"}, {"problems": [1, {"name": "x", "functions": "abc", "signals": 4}]}, {"weights": [1]}, {"weights": {"fit": 5, "enough": 1e400}}, {"proofs": 5}, {"never_say": 3}])
def test_nonsense_settings_never_break_the_app(junk):
    s = seller.clean(junk)
    assert s["problems"] and s["weights"]["enough"] and s["company"]


def test_half_an_emoji_and_control_characters(web):
    r = web.post("/api/contacts", content=b'{"name": "Jo \\ud83d\\u0000 Park", "company": "Acme", "status": "do_not_contact"}', headers={"Content-Type": "application/json"})
    assert r.status_code == 200 and r.json()["name"] == "Jo  Park"
    r = web.post("/api/runs", content=b'{"prospect": {"name": 5, "website": "\\ud83d"}}', headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and "doesn't fit" in r.json()["detail"]

"""Whole runs on the live path, with a made-up internet."""
from tests.conftest import ago, settle

TEAM = "<body><h1>Team</h1><h3>Jo Park</h3><p>Chief Marketing Officer</p><h3>Lee Wong</h3><p>Chief Executive Officer</p><h3>Sam Dole</h3><p>Chief Financial Officer</p></body>"
P = {"name": "Jo Park", "role": "CMO", "company": "Acme", "website": "acme.com"}
NEWS = {"url": "https://paper.com/jo", "title": "Jo Park on marketing at Acme", "text": "Jo Park, Chief Marketing Officer at Acme, is blunt. “We kept selling to the wrong audience for a year,” Park says.", "publisher": "The Paper", "day": ago(40)}
HERE = {"claims": [{"doc": "P1", "status": "works_there", "role": "Chief Marketing Officer", "quote": "Jo Park, Chief Marketing Officer at Acme"}]}
FOUND = {"doc": "D1", "quote": "We kept selling to the wrong audience for a year", "kind": "own_words", "headline": "Sold to the wrong audience", "functions": ["marketing"], "problem_id": "market_fit", "problem_words": "wrong audience", "why": "x"}
DRAFT = {"subject": "the wrong audience", "sentences": [
    {"text": "You said you kept selling to the wrong audience for a year.", "source": "H1"}, {"text": "My guess is that customers were telling you so all along, in places nobody had time to read.", "source": None},
    {"text": "Loopback reads what customers write and shows you what to fix first.", "source": "S1"}, {"text": "What finally made it clear?", "source": None}]}
COLD = {"could_go_to_anyone": False, "reads_as": "homework", "goes_too_far": None, "fix": None}


def set_up(w, **more):
    w["pages"].update({"acme.com": "<body><a href='/team'>Our team</a></body>", "acme.com/team": TEAM})
    w["found"]["Jo Park"] = [NEWS]
    w["ai"].update({"IdentityRead": [HERE], "ResearchRead": [{"findings": [FOUND]}], "DraftWritten": [DRAFT], "ColdRead": [COLD], **more})


def start(web, **p):
    r = web.post("/api/runs", json={"prospect": {**P, **p}, "channel": "auto"})
    assert r.status_code == 200, r.text
    return settle(web, r.json()["id"])


def test_from_name_to_approved(web, world):
    set_up(world)
    r = start(web)
    assert r["status"] == "ready", r["headline"]
    assert r["person"]["verdict"] == "confirmed" and r["person"]["sources"] == 2
    assert r["channel"] == "email" and all(c["ok"] for c in r["drafts"]["email"]["checks"])
    r = web.post(f"/api/runs/{r['id']}/approve", json={}).json()
    assert r["status"] == "approved"
    assert "wrong audience" in web.get("/api/export.csv").text


def test_an_invented_quote_never_gets_through(web, world):
    set_up(world, ResearchRead=[{"findings": [{**FOUND, "quote": "We doubled revenue by listening to customers"}]}])
    r = start(web)
    assert r["status"] == "held" and r["hooks"][0]["failed"]["gate"] == "quote" and not r["drafts"]


def test_one_source_is_not_enough(web, world):
    set_up(world)
    world["found"].clear()
    world["ai"]["IdentityRead"] = [{"claims": []}]
    r = start(web)
    assert r["status"] == "question" and r["person"]["verdict"] == "unclear"
    world["found"]["Jo Park"] = [NEWS]
    web.post(f"/api/runs/{r['id']}/answer", json={"option": "vouch"})
    r = settle(web, r["id"])
    assert r["person"]["verdict"] == "vouched" and r["status"] == "ready"


def test_the_companys_own_press_release_is_not_independent(web, world):
    set_up(world)
    world["found"]["Jo Park"] = [{**NEWS, "url": "https://wire.com/1", "text": "(GLOBE NEWSWIRE) Acme today announced Jo Park, Chief Marketing Officer at Acme, will speak."}]
    r = start(web)
    assert r["person"]["verdict"] == "unclear" and r["person"]["claims"][0]["why_not"] == "The company's own words"


def test_left_for_a_private_reason(web, world):
    set_up(world)
    world["pages"]["acme.com/team"] = TEAM.replace("Jo Park", "Ana Ruiz").replace("</body>", "<div hidden>Jo Park</div></body>")
    world["found"]["Jo Park"] = [{**NEWS, "title": "Acme marketing chief steps down after diagnosis", "text": "Acme said Jo Park has stepped down as Chief Marketing Officer. She was diagnosed with a serious illness."}]
    world["ai"]["IdentityRead"] = [{"claims": [{"doc": "P1", "status": "left", "quote": "Jo Park has stepped down as Chief Marketing Officer", "new_company": "Elsewhere"}]}]
    r = start(web)
    assert r["person"]["verdict"] == "conflict" and r["person"]["hidden"]
    assert [o["id"] for o in r["question"]["options"]] == ["replace", "drop"]  # Following them isn't offered.
    assert "Ana Ruiz" in r["question"]["options"][0]["label"]
    assert "diagnos" not in str(r).lower() and "illness" not in str(r).lower()


def test_plain_code_catches_a_departure_the_ai_missed(web, world):
    set_up(world)
    world["pages"]["acme.com/team"] = TEAM.replace("Jo Park", "Ana Ruiz")
    world["found"]["Jo Park"] = [{**NEWS, "text": "Jo Park has left Acme after four years as Chief Marketing Officer to start a bakery."}]
    world["ai"]["IdentityRead"] = [{"claims": [{"doc": "P1", "status": "works_there", "quote": "after four years as Chief Marketing Officer"}]}]
    assert start(web)["person"]["verdict"] == "conflict"


def test_words_from_an_earlier_job(web, world):
    set_up(world, ResearchRead=[{"findings": [{**FOUND, "doc": "D1"}]}], IdentityRead=[{"claims": [{**HERE["claims"][0], "since": ago(10)[:7]}]}])
    r = start(web)
    assert r["status"] == "held" and r["hooks"][0]["failed"]["gate"] == "era"


def test_quiet_person_gets_a_job_board_hook(web, world):
    set_up(world, ResearchRead=[{"findings": [{**FOUND, "doc": "J1", "kind": "their_company", "quote": "You will run customer research and rewrite our positioning from what buyers tell us"}]}])
    ad = "Acme is hiring. You will run customer research and rewrite our positioning from what buyers tell us."
    world["feeds"]["boards-api.greenhouse.io/v1/boards/acme"] = {"jobs": [
        {"title": "Product Marketing Manager", "departments": [{"name": "Marketing"}], "location": {"name": "Pune"}, "first_published": ago(8), "absolute_url": "https://job/1", "content": ad},
        {"title": "Brand Designer", "departments": [{"name": "Marketing"}], "location": {"name": "Pune"}, "first_published": ago(700), "absolute_url": "https://job/2", "content": "Acme brand work"}]}
    world["ai"]["DraftWritten"] = [{"subject": "", "sentences": [{"text": "Your ad for a Product Marketing Manager asks them to rewrite the positioning from customer research.", "source": "H1"},
        {"text": "We turn open-ended feedback into a ranked list of what to fix first.", "source": "S1"}, {"text": "Where does that research come from today?", "source": None}]}]
    r = start(web)
    assert r["status"] == "ready", r["headline"]
    h = r["hooks"][0]
    assert h["kind"] == "their_team" and "1 open marketing role." in h["extra"]  # The two-year-old ad isn't counted.
    assert r["channel"] == "li_message"


def test_a_bad_draft_is_written_again_with_the_reason(web, world):
    worse = {"subject": "hello", "sentences": [{"text": "We help 500 companies like Acme reach out better.", "source": "H1"}]}
    set_up(world, DraftWritten=[worse, DRAFT])
    r = start(web)
    assert r["status"] == "ready" and r["drafts"]["email"]["rewrites"] == 1
    assert "isn't in any source" in world["prompts"][-2][1]


def test_a_draft_that_still_fails_cannot_be_approved(web, world):
    set_up(world, DraftWritten=[{"subject": "hello", "sentences": [{"text": "We help 500 companies like Acme.", "source": "H1"}]}])
    r = start(web)
    a = web.post(f"/api/runs/{r['id']}/approve", json={})
    assert a.status_code == 422 and "still fails" in a.json()["detail"]


def test_edits_are_checked_too(web, world):
    set_up(world)
    r = start(web)
    text = " ".join(s["text"] for s in DRAFT["sentences"]).replace("for a year", "for 3 years in Brazil")
    c = web.post(f"/api/runs/{r['id']}/check", json={"text": text, "subject": "x"}).json()["checks"]
    assert not next(x for x in c if x["key"] == "invented")["ok"]
    c = web.post(f"/api/runs/{r['id']}/check", json={"text": text, "subject": "x", "vouched": True}).json()["checks"]
    assert next(x for x in c if x["key"] == "invented")["ok"]


def test_company_without_a_person(web, world):
    set_up(world)
    r = start(web, name="")
    assert r["question"]["kind"] == "pick" and r["question"]["options"][0]["label"] == "Jo Park"
    made = web.post(f"/api/runs/{r['id']}/answer", json={"option": "pick0"}).json()["id"]
    assert settle(web, made)["status"] == "ready"


def test_pasted_text_is_a_source(web, world):
    set_up(world, ResearchRead=[{"findings": []}, {"findings": [{**FOUND, "doc": "N1", "quote": "our messaging is a mess and we are starting over"}]}])
    r = start(web)
    assert r["status"] == "held"
    web.post(f"/api/runs/{r['id']}/note", json={"text": "Jo Park of Acme on LinkedIn: honestly our messaging is a mess and we are starting over"})
    r = settle(web, r["id"])
    assert r["hooks"][0]["pasted"] and not r["hooks"][0]["failed"]


def test_ai_trouble_is_explained(web, world):
    set_up(world, IdentityRead=["this is not json"])
    r = start(web)
    assert r["status"] == "failed" and "usable answer" in r["headline"]
    world["ai"]["IdentityRead"] = [HERE]
    web.post(f"/api/runs/{r['id']}/retry", json={})
    assert settle(web, r["id"])["status"] == "ready"


def test_opt_out_from_a_review_holds_from_then_on(web, world):
    set_up(world)
    r = start(web)
    web.post(f"/api/runs/{r['id']}/optout", json={})
    before = len(world["opened"])
    r = start(web)
    assert r["status"] == "stopped" and len(world["opened"]) == before


def test_a_reprinted_article_keeps_its_real_age(web, world):
    set_up(world)
    world["pages"]["paper.com/jo"] = '<head><meta property="article:published_time" content="2021-03-02"></head><body><p>' + NEWS["text"] + "</p></body>"
    r = start(web)
    assert r["person"]["verdict"] == "unclear"  # The search engine said 40 days ago. The page says 2021.
    web.post(f"/api/runs/{r['id']}/answer", json={"option": "vouch"})
    r = settle(web, r["id"])
    assert r["status"] == "held" and r["hooks"][0]["failed"]["gate"] == "age"


def test_a_slip_in_copying_gets_one_more_try(web, world):
    wrong = {**FOUND, "quote": "We kept on selling to a wrong audience for years"}
    set_up(world, ResearchRead=[{"findings": [wrong]}, {"findings": [FOUND]}])
    r = start(web)
    assert r["status"] == "ready" and r["hooks"][0]["quote"] == FOUND["quote"] and len(r["hooks"]) == 1

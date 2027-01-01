"""No website given: who does the rep mean?"""
from app import config
from app.rules import names
from app.sources import apis
from tests.conftest import ago, settle
from tests.test_live import NEWS, set_up

ACME = {**NEWS, "publisher": "The Paper"}
BETA = {"url": "https://fair.com/x", "title": "Speakers", "text": "Jo Park, Head of Buying at Beta Stores, opens the day.", "publisher": "Trade Fair", "day": ago(10)}
OLD = {"url": "https://old.com/x", "title": "Jo Park leaves Gamma", "text": "Jo Park has left Gamma Foods after six years.", "publisher": "Old News", "day": ago(5)}
A = {"doc": "W1", "company": "Acme", "role": "Chief Marketing Officer", "now": True, "quote": "Jo Park, Chief Marketing Officer at Acme"}
B = {"doc": "W2", "company": "Beta Stores", "role": "Head of Buying", "now": True, "quote": "Jo Park, Head of Buying at Beta Stores"}
G = {"doc": "W3", "company": "Gamma Foods", "role": "", "now": True, "quote": "Jo Park has left Gamma Foods"}
FAKE = {"doc": "W1", "company": "Delta Bank", "role": "CEO", "now": True, "quote": "Jo Park, Chief Marketing Officer at Acme"}


def go(web, **p):
    r = web.post("/api/runs", json={"prospect": {"name": "Jo Park", **p}})
    assert r.status_code == 200, r.text
    return settle(web, r.json()["id"])


def ready(world, people, found=(ACME, BETA, OLD)):
    set_up(world, PeopleFound=[{"people": people}])
    world["found"]["Jo Park"] = list(found)
    world["found"]["Acme official website"] = [{"url": "https://www.linkedin.com/company/acme", "title": "Acme", "text": "Acme"}, {"url": "https://acmefans.org", "title": "Fans of Acme", "text": "Acme"}, {"url": "https://acme.com/", "title": "Acme", "text": "Acme"}]
    world["pages"]["acme.com"] = "<body><p>Welcome to Acme</p><a href='/team'>Our team</a></body>"


def test_it_lists_everyone_and_the_rep_chooses(web, world):
    ready(world, [B, G, A, FAKE])
    r = go(web)
    o = r["question"]["options"]
    assert r["status"] == "question" and "3 companies" in r["question"]["text"]
    assert [x.get("company") for x in o] == ["Beta Stores", "Acme", "Gamma Foods", None, None]  # Today's jobs first, newest first. The invented one is out.
    assert "earlier job" in o[2]["detail"] and o[0]["url"] == "https://fair.com/x"
    web.post(f"/api/runs/{r['id']}/answer", json={"option": o[1]["id"]})
    r = settle(web, r["id"])
    assert r["status"] == "ready" and r["prospect"]["website"] == "acme.com" and r["site_found"] and r["person"]["verdict"] == "confirmed"


def test_the_typed_company_comes_first(web, world):
    ready(world, [B, A])
    assert go(web, company="Acme")["question"]["options"][0]["company"] == "Acme"


def test_a_typed_company_nobody_mentions_can_be_kept(web, world):
    ready(world, [B])
    o = go(web, company="Acme")["question"]["options"]
    assert [x["id"] for x in o] == ["who0", "typed", "fill", "drop"]


def test_no_question_when_only_the_typed_company_turns_up(web, world):
    ready(world, [A], [ACME])
    r = go(web, company="Acme")
    assert r["status"] == "ready" and r["prospect"]["website"] == "acme.com"


def test_nobody_found_says_so_and_offers_the_form(web, world):
    ready(world, [], [])
    r = go(web)
    assert "Couldn't find" in r["headline"]
    assert web.post(f"/api/runs/{r['id']}/answer", json={"option": "fill"}).json() == {"id": r["id"]}
    assert web.get(f"/api/runs/{r['id']}").json()["question"]["kind"] == "where"


def test_the_do_not_contact_list_still_comes_first(web, world):
    ready(world, [A, B])
    web.post("/api/contacts", json={"name": "Jo Park", "company": "Acme", "status": "do_not_contact"})
    r = go(web)
    assert r["question"]["kind"] == "maybe_opted_out" and not world["asked"]
    web.post(f"/api/runs/{r['id']}/answer", json={"option": "allow"})
    r = settle(web, r["id"])
    acme = next(o for o in r["question"]["options"] if o.get("company") == "Acme")
    web.post(f"/api/runs/{r['id']}/answer", json={"option": acme["id"]})
    assert settle(web, r["id"])["status"] == "stopped"


def test_a_search_outage_here_is_not_nobody_found(web, world, monkeypatch):
    ready(world, [A])

    async def down(*a, **k):
        raise apis.SearchDown("The search service didn't answer.")
    monkeypatch.setattr(apis, "search", down)
    assert go(web)["status"] == "failed"


def test_without_a_website_the_companys_page_is_still_its_own_voice(web, world):
    ready(world, [A], [{**ACME, "url": "https://acme.com/blog/jo"}])
    world["found"].pop("Acme official website")
    r = go(web, company="Acme")
    assert r["prospect"]["website"] == "" and r["person"]["verdict"] == "unclear"


def test_only_a_company(web, world):
    ready(world, [])
    r = web.post("/api/runs", json={"prospect": {"company": "Acme"}}).json()
    r = settle(web, r["id"])
    assert r["question"]["kind"] == "pick" and r["question"]["options"][0]["name"] == "Jo Park"


def test_the_saved_example(web):
    r = settle(web, web.post("/api/runs", json={"case": "same_name"}).json()["id"])
    o = r["question"]["options"]
    assert len(o) == 5 and web.post(f"/api/runs/{r['id']}/answer", json={"option": o[1]["id"]}).status_code == 422
    web.post(f"/api/runs/{r['id']}/answer", json={"option": o[0]["id"]})
    r = settle(web, r["id"])
    assert r["status"] == "ready" and r["prospect"]["company"] == "Larkfield Pay"


def test_without_keys_a_website_is_needed(web, monkeypatch):
    monkeypatch.setattr(config, "HAS_SEARCH", False)
    r = web.post("/api/runs", json={"prospect": {"name": "Jo Park", "company": "Acme"}})
    assert r.status_code == 422 and "website" in r.json()["detail"]


def test_addresses_that_look_like_the_company():
    ok = names.own_address
    assert ok("larkfieldpay.com", "Larkfield Pay") and ok("tcs.com", "Tata Consultancy Services") and ok("larkfield.io", "Larkfield Pay")
    assert ok("acmehq.com", "Acme") and not ok("acmefans.org", "Acme") and not ok("paper.com", "Acme")

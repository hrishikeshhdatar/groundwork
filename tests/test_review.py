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
    claim = lambda n, days: {"doc": f"P{n}", "status": "works_there", "independent": True, "date": ago(days), "role": "CFO", "publisher": f"Paper {n}", "url": f"https://paper{n}.com/a", "kind": "article", "since": None, "private_reason": False}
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
    assert web.post("/api/runs/examples").json()["started"] == 11
    runs = web.get("/api/runs").json()
    assert len(runs) == 11
    done = [settle(web, r["id"]) for r in runs]
    assert sorted(r["status"] for r in done) == ["held"] + ["question"] * 3 + ["ready"] * 6 + ["stopped"] and all(r["ai"] != "live" for r in done)
    assert all(r["shipped"] for r in runs)
    assert web.post("/api/runs/examples").status_code == 422


def test_a_new_visitor_gets_examples_once_and_not_after_deleting_them(web):
    assert web.post("/api/runs/examples?first=1").json()["started"] == 11
    assert all(r["status"] not in ("queued", "working", "failed") for r in web.get("/api/runs").json())
    web.delete("/api/desk")
    assert web.post("/api/runs/examples?first=1").json()["started"] == 0 and web.get("/api/runs").json() == []
    assert web.post("/api/runs/examples").json()["started"] == 11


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


# Found with real people on the live site ---------------------------------------------------
GHERSON = "IBM Senior Vice President of HR and CHRO Diane Gherson announced her successor, Nickle LaMoreaux, this week as she has decided to retire."


def pod(show, days, words="Jo Park, Chief Marketing Officer at Acme, joins the show."):
    return {"kind": "podcast", "url": f"https://podcasts.apple.com/us/podcast/x/id{abs(hash(show))}", "title": show, "publisher": show, "date": ago(days), "text": f"{words} {' '.join(f'{show[::-1]}{i} talks about {days + i} things' for i in range(4))}."}


def judged(docs, claims=None, role="Chief Marketing Officer", **more):
    from datetime import date
    docs = {f"P{i}": d for i, d in enumerate(docs, 1)}
    from app.shapes import Claim
    cs = [Claim(**c) for c in claims] if claims else identity.claims_by_rule(docs, "Jo Park", "Acme", "acme.com")
    good = identity.separate(identity.proven(cs, docs, "Jo Park", "Acme", "acme.com"), docs, "acme.com", "Acme")
    return identity.decide({"name": "Jo Park", "role": role, "company": "Acme"}, None, [], good, None, date.today(), **more)


def test_the_successor_is_not_the_one_who_retires():
    assert not identity.says_left(GHERSON, "Nickle LaMoreaux", "IBM") and identity.incoming(GHERSON, "Nickle LaMoreaux")
    assert not identity.says_left("Ana Ruiz stepped down and was succeeded by Jo Park at Acme.", "Jo Park", "Acme")
    assert identity.says_left("Jo Park stepped down and was succeeded by Ana Ruiz at Acme.", "Jo Park", "Acme")


def test_two_podcasts_on_one_platform_are_two_sources():
    assert judged([pod("Leaders Weekly", 40), pod("Brand Talk", 90)])["verdict"] == "confirmed"
    assert judged([pod("Leaders Weekly", 40), pod("Leaders Weekly", 90)])["verdict"] == "unclear"


def test_the_companys_own_podcast_is_its_own_voice():
    assert judged([pod("Leaders Weekly", 40), pod("Inside Service, with Acme", 90)])["verdict"] == "unclear"


def test_an_old_goodbye_does_not_beat_a_newer_hello():
    d = judged([pod("HR News", 2300, "Jo Park has left Acme."), pod("Leaders Weekly", 500)])
    assert d["verdict"] == "unclear" and "No recent source" in d["title"] and "Leaders Weekly" in d["text"]
    assert judged([pod("HR News", 100, "Jo Park has left Acme."), pod("Leaders Weekly", 500)])["verdict"] == "conflict"


def test_a_promotion_is_not_a_departure():
    docs = [pod("Trade News", 200, "Acme has promoted Jo Park to president of brands, a new role."), pod("Leaders Weekly", 40, "Acme president of brands Jo Park joins the show.")]
    d = judged(docs, [{"doc": "P1", "status": "leaving", "role": "CMO", "new_role": "President of Brands", "quote": "Acme has promoted Jo Park to president of brands"}, {"doc": "P2", "status": "works_there", "role": "President of Brands", "quote": "Acme president of brands Jo Park joins the show"}])
    assert d["verdict"] == "confirmed" and d["role"] == "President of Brands"
    left = judged([pod("Trade News", 20, "Jo Park has left Acme and was named president of Beta.")], [{"doc": "P1", "status": "left", "new_role": "President", "new_company": "Beta", "quote": "Jo Park has left Acme and was named president of Beta"}])
    assert left["verdict"] == "conflict"


def test_people_directories_are_one_voice():
    d = lambda site, days: {"kind": "article", "url": f"https://{site}/jo", "title": "Jo Park", "publisher": site, "date": ago(days), "text": f"Jo Park is Chief Marketing Officer at Acme. Listed on {site} with {days} other people we know of."}
    assert judged([d("theorg.com", 20), d("zoominfo.com", 30), d("rocketreach.co", 40)])["verdict"] == "unclear"


def test_one_fresh_source_and_several_older_ones():
    assert judged([pod("Leaders Weekly", 40), pod("Brand Talk", 500), pod("Old Show", 900)])["verdict"] == "confirmed"


def test_the_title_next_to_the_name_is_theirs():
    near = lambda s: identity.role_near(s, "Jo Park", "Acme").lower()
    assert near("Acme's Senior Director of Human Support Bobby Cole and VP of Customer Support Jo Park explore strategies") == "vp of customer support"
    assert near("Join Al Reed, Founder & CEO of Beta, and Jo Park, VP of Customer Support, Acme") == "vp of customer support"
    assert near("Jo Park, Chief Marketing Officer at Acme") == "chief marketing officer"


def test_a_page_about_them_on_the_companys_site():
    page = lambda u, day=None: {"url": u, "date": day, "kind": "article"}
    ok = lambda u, day=None: identity.profile_page(page(u, day), "acme.com", "Jo Park")
    assert ok("https://newsroom.acme.com/Jo-Park?x=1") and ok("https://acme.com/people/jo-park.html")
    assert not ok("https://acme.com/news/acme-names-jo-park-chief-marketing-officer") and not ok("https://other.com/jo-park") and not ok("https://acme.com/jo-park", ago(9))


def test_a_departure_can_be_overruled_by_the_rep(web, world):
    set_up(world)
    world["pages"]["acme.com/team"] = "<body></body>"
    world["found"]["Jo Park"] = [{**NEWS, "text": NEWS["text"] + " Jo Park has left Acme."}]
    world["ai"]["IdentityRead"] = [{"claims": []}]
    r = start(web)
    assert r["person"]["verdict"] == "conflict" and "vouch" in [o["id"] for o in r["question"]["options"]]
    web.post(f"/api/runs/{r['id']}/answer", json={"option": "vouch"})
    assert settle(web, r["id"])["person"]["verdict"] == "vouched"


def test_the_dashboard_counts_questions(web, world):
    people(world, [])
    go(web)
    s = web.get("/api/stats").json()
    assert (s["stopped"], s["done"]) == (1, 1)


KOTAK = "Ashok Vaswani, Managing Director and CEO of Kotak Mahindra Bank, has decided not to seek reappointment when his term ends on December 31, 2026"


def test_an_announced_exit_stands_although_newer_pages_use_the_title():
    assert identity.says_left(KOTAK, "Ashok Vaswani", "Kotak Mahindra Bank")
    d = judged([pod("Business Daily", 180, "Acme chief Jo Park will step down when her term ends in December."), pod("Leaders Weekly", 10), pod("Brand Talk", 20)])
    assert d["verdict"] == "conflict" and "is leaving" in d["title"]


def test_a_departure_found_during_research_stops_the_message(web, world):
    set_up(world)
    world["found"]["Acme news"] = [{"url": "https://tube.com/x", "title": "Acme CEO Exit: Why Jo Park Is Stepping Down And What Happens Next | ET", "text": "During her tenure Acme navigated a hard market while it kept investing in customer feedback and new shops.", "publisher": "Tube", "day": ago(30)}]
    r = start(web)
    assert r["status"] == "question" and "Jo Park is leaving Acme" == r["headline"] and not r["drafts"]
    web.post(f"/api/runs/{r['id']}/answer", json={"option": "vouch"})
    assert settle(web, r["id"])["status"] == "ready"


def test_staying_words_are_not_an_exit():
    for s in ["Jo Park said Acme will not seek an extension of the lease.", "Jo Park of Acme is not stepping back from the market.", "Jo Park, Acme's CEO, says shoppers leave when queues grow."]:
        assert not identity.says_left(s, "Jo Park", "Acme"), s


def test_a_hook_about_losing_jobs_is_out_after_job_cuts(web, world):
    q = "employees think, why would I contribute to building an agent if it's going to take my job?"
    page = NEWS["text"] + f" “Without that, {q}” Park says."
    set_up(world, ResearchRead=[{"findings": [{**FOUND, "quote": q, "headline": "Fears about AI replacing jobs", "problem_id": "employee_voice", "problem_words": "employees think", "functions": ["marketing"]}, FOUND]}])
    world["found"]["Jo Park"] = [{**NEWS, "text": page}]
    world["found"]["Acme news"] = [{"url": "https://paper.com/cuts", "title": "Acme cuts 200 jobs", "text": "Acme cut 200 jobs across its offices.", "publisher": "The Paper", "day": ago(10)}]
    r = start(web)
    h = {h["quote"]: h for h in r["hooks"]}
    assert r["care"] and "job cuts" in h[q]["failed"]["why"] and r["pick"] != h[q]["id"]


def test_the_same_company_under_two_names_is_one_person(web, world):
    page = "Jo Park, Chief Marketing Officer at Acme, spoke. Jo Park joins Acme from Beta Stores, where she was a buyer."
    people(world, [A, {"doc": "W2", "company": "Acme Foods", "role": "CMO", "now": False, "quote": "Acme Foods promotes longtime CMO Jo Park"}, {"doc": "W3", "company": "Beta Stores", "role": "buyer", "now": False, "quote": "Jo Park joins Acme from Beta Stores"}],
           [{**ACME, "text": page}, {**ACME, "url": "https://b.com/2", "text": "Acme Foods promotes longtime CMO Jo Park"}, {**ACME, "url": "https://c.com/3", "text": "Jo Park joins Acme from Beta Stores"}])
    o = [x for x in go(web)["question"]["options"] if x["id"].startswith("who")]
    assert len(o) == 1 and o[0]["company"] == "Acme"


def test_we_is_never_about_them():
    s = lambda t: [{"text": t, "source": "H1"}, {"text": "Do they still come in every week?", "source": None}]
    bad = lambda t: any(c["key"] == "credit" and not c["ok"] for c in drafts.check("li_message", "", s(t), CTX))
    assert bad("Your team wrote that today we answer the same requests every week.") and not bad("Your team wrote that you answer the same requests every week.")
    assert not bad("You said “we were sending the same requests every week”.")


def test_a_question_gets_its_question_mark():
    from app.steps.draft import tidy
    assert tidy([{"text": "How do you find these causes.", "source": None}])[0]["text"] == "How do you find these causes?"
    assert tidy([{"text": "We read feedback. Do you?", "source": None}])[0]["text"] == "We read feedback. Do you?"
    assert tidy([{"text": "What you said stands.", "source": "H1"}])[0]["text"] == "What you said stands."


def test_long_after_the_announcement_they_have_left():
    assert "has left" in judged([pod("Business Daily", 300, "Acme chief Jo Park will depart from her position.")])["title"]
    assert "is leaving" in judged([pod("Business Daily", 20, "Acme chief Jo Park will depart from her position.")])["title"]

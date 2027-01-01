"""LinkedIn through the search engine: who it is, where they work, what they posted. Nothing is ever opened there."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app.sources import apis, linkedin
from tests.test_live import FOUND, P, TEAM, set_up, settle, start


def post_url(slug, days):
    ms = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp() * 1000)
    return f"https://www.linkedin.com/posts/{slug}_some-words-activity-{ms << 22}-AbCd"


def d(url, title, text=""):
    return apis.doc("article", url, title, text, via_search=True)


@pytest.mark.parametrize("title,text,here,company", [
    ("Jo Park - CMO at Acme | LinkedIn", "", True, "Acme"),
    ("Jo Park - Acme | LinkedIn", "Jo Park\nMarketing leader\nAbout\nWords", False, ""),
    ("Jo Park", "# Jo Park\nCMO | Storyteller\nProfile Location: Dublin\nAbout\nHi\nExperience\n### CMO at Acme\nDates: January 2024 – Present\n### VP at Beta\nDates: May 2020 – December 2023", True, "Acme"),
    ("Jo Park", "Jo Park VP Marketing at Zeta (formerly Acme) | Speaker Profile Location: Ireland About The future", False, "Zeta"),
    ("Jo Park - CMO at Beta | LinkedIn", "ex-Acme", False, "Beta")])
def test_the_headline_says_where_they_work(title, text, here, company):
    p = linkedin.read_profile(d("https://ie.linkedin.com/in/jo-park-1", title, text), "Jo Park", "Acme")
    assert p["here"] is here and (here or not company or p["company"] == company) and p["slug"] == "jo-park-1"


def test_a_short_name_counts_only_with_the_company():
    assert linkedin.read_profile(d("https://linkedin.com/in/x", "Jo P.", "Jo P. CMO at Acme About me"), "Jo Park", "Acme")["here"]
    assert linkedin.read_profile(d("https://linkedin.com/in/x", "Jo P.", "Jo P. CMO at Beta About me"), "Jo Park", "Acme") is None
    assert linkedin.read_profile(d("https://linkedin.com/in/x", "Joan Park - CMO at Acme"), "Jo Park", "Acme") is None


def test_old_jobs_and_contact_details_stay_out():
    p = linkedin.read_profile(d("https://linkedin.com/in/x", "Jo Park - CMO at Acme", "Jo Park CMO at Acme About jo@me.com Experience Intern at Oldco"), "Jo Park", "Acme")
    assert "Oldco" not in str(p) and "@" not in str(p)


def test_a_post_is_dated_by_its_number_and_cut_before_the_comments():
    url = post_url("jo-park-1", 12)
    me = {"slug": "jo-park-1", "knows_company": True}
    x = linkedin.read_post(d(url, "Jo Park on LinkedIn", "We read every comment by hand for a year and never saw the pattern.\n14 Comments\nAnn Lee\nSame here at Beta"), "Jo Park", "Acme", "", me)
    assert x["kind"] == "post" and abs((date.today() - date.fromisoformat(x["date"])).days - 12) <= 1 and "Ann Lee" not in x["text"]
    assert linkedin.read_post(d(post_url("joe-parker-9", 12), "x", "We read every comment by hand for a year and never saw it."), "Jo Park", "Acme", "", me) is None
    assert linkedin.read_post(d(post_url("jo-park-77", 12), "x", "We read every comment by hand for a year and never saw it."), "Jo Park", "Acme", "", None) is None  # A namesake, as far as anybody knows.
    assert linkedin.read_post(d(url, "x", "Jo Park reposted this\nWe read every comment by hand for a year."), "Jo Park", "Acme", "", me) is None


@pytest.mark.parametrize("text,to", [("I'm happy to share that I'm starting a new position as Chief Marketing Officer at Zeta Labs!", "Zeta Labs"), ("I've just joined Zeta Labs as their new CMO.", "Zeta Labs"),
                                     ("I'm starting a new position as CMO at Acme!", None), ("We joined forces with Zeta Labs at the summit to talk about growth.", None), ("She is starting small with Python and likes it a lot.", None)])
def test_a_new_job_is_noticed_in_a_post(text, to, monkeypatch):
    import asyncio

    async def search(q, **k):
        return [d("https://linkedin.com/in/jo-park-1", "Jo Park - CMO at Acme"), d(post_url("jo-park-1", 20), "x", text)]
    monkeypatch.setattr(apis, "search", search)
    got = asyncio.run(linkedin.look("Jo Park", "Acme"))
    assert (got["moved"] or {}).get("company") == to


PROFILE = {"url": "https://www.linkedin.com/in/jo-park-1", "title": "Jo Park - Chief Marketing Officer at Acme | LinkedIn", "text": "Jo Park Chief Marketing Officer at Acme About Hi"}
SAID = "We read every customer comment by hand for a year and still guessed what our positioning should be"


def test_every_live_prospect_is_looked_up_and_a_post_can_be_the_reason(web, world):
    set_up(world, ResearchRead=[{"findings": [{**FOUND, "doc": "D2", "quote": SAID, "headline": "Read comments by hand", "problem_words": "positioning"}]}],
           DraftWritten=[{"subject": "comments by hand", "sentences": [{"text": "You said you read every customer comment by hand for a year and still had to guess at your positioning.", "source": "H1"}, {"text": "I'd guess the same thing came up every week and nobody had time to count it.", "source": None},
                                                                   {"text": "Loopback reads what customers write and shows you what to fix first.", "source": "S1"}, {"text": "Who reads them today?", "source": None}]}])
    world["found"]["LinkedIn"] = [PROFILE, {"url": post_url("jo-park-1", 9), "title": "Jo Park on LinkedIn", "text": SAID + "."}]
    r = start(web)
    assert sum("LinkedIn" in q for q in world["asked"]) == 2
    assert r["status"] == "ready", r["headline"]
    h = next(h for h in r["hooks"] if h["id"] == r["pick"])
    assert h["said"] and "linkedin.com/posts" in h["url"] and h["when"].startswith("9")
    assert r["linkedin"]["profile"]["here"] and len(r["linkedin"]["posts"]) == 1 and "text" not in r["linkedin"]["posts"][0]
    assert not any("linkedin.com" in u for u in world["opened"])


def test_without_linkedin_the_run_goes_on(web, world, monkeypatch):
    set_up(world)
    working = apis.search

    async def search(q, **k):
        if "LinkedIn" in q:
            raise apis.SearchDown("The search allowance is used up for now.")
        return await working(q, **k)
    monkeypatch.setattr(apis, "search", search)
    r = start(web)
    assert r["status"] == "ready" and r["linkedin"]["down"]


def test_a_move_on_linkedin_stops_the_run(web, world):
    set_up(world)
    world["found"]["LinkedIn"] = [PROFILE, {"url": post_url("jo-park-1", 15), "title": "x", "text": "I'm happy to share that I'm starting a new position as CMO at Zeta Labs!"}]
    r = start(web)
    assert r["status"] == "question" and "Zeta Labs" in r["headline"] and [o["id"] for o in r["question"]["options"]] == ["follow", "vouch", "drop"]


def test_a_profile_link_is_understood_wherever_it_is_typed(web, world):
    set_up(world)
    r = start(web, website="https://www.linkedin.com/in/jo-park-1/", company="Acme")
    assert r["prospect"]["linkedin"] == "jo-park-1" and "linkedin" not in r["prospect"]["website"]
    assert any("linkedin.com/in/jo-park-1" in q for q in world["asked"])


def test_a_bare_link_is_no_evidence(web, world):
    set_up(world, ResearchRead=[{"findings": []}])
    r = start(web)
    got = web.post(f"/api/runs/{r['id']}/note", json={"text": "https://www.linkedin.com/posts/jo-park-1_abc-activity-7412345678901234567-x"})
    assert got.status_code == 422 and "link alone" in got.json()["detail"]


def test_only_what_the_author_wrote_is_kept():
    raw = ("Des Traynor’s Post\nView profile for Des Traynor\nDes Traynor\nCo-Founder of Intercom\n2w\nReport this post\nWe launched a lot today: \\ Fin now does [Customer Success](https://x.com/a)! \\ It was a long year for the team.\n"
           "View profile for Ann Lee\nAnn Lee\nSomething Ann wrote about the launch herself.\n41 Comments\nBo Ray\nGreat!")
    x = linkedin.read_post(d(post_url("destraynor", 30), "x", raw), "Des Traynor", "Intercom", "", {"slug": "destraynor", "knows_company": True})
    assert x["text"] == "We launched a lot today:\nFin now does Customer Success!\nIt was a long year for the team." and x["title"].startswith("Des Traynor on LinkedIn: We launched")


def test_a_place_is_no_headline():
    p = linkedin.read_profile(d("https://linkedin.com/in/destraynor", "Des Traynor", "Des Traynor\nFin Dublin, County Dublin, Ireland, IE\nAbout\nIntercom"), "Des Traynor", "Intercom")
    assert p["headline"] == "Fin" or p["headline"] == "", p


def test_a_copy_with_labels():
    p = linkedin.read_profile(d("https://linkedin.com/in/jo", "Jo Park", "# Jo Park\nHeadline: Business Owner at Acme Current role: Business Owner Location: Pune\nExperience"), "Jo Park", "Acme")
    assert p["headline"] == "Business Owner at Acme" and p["here"] and p["role"] == "Business Owner"


def test_a_profile_without_a_clear_employer_goes_on_in_the_same_run(web, world):
    set_up(world, PeopleFound=[{"people": []}], IdentityRead=[{"claims": []}])
    world["found"]["LinkedIn"] = [{"url": "https://in.linkedin.com/in/jo-park-7", "title": "Jo Park | LinkedIn", "text": "Jo Park\nState College | Oldco Capital | CFA L1 Cleared\nAbout\nHi"}]
    r = start(web, website="", company="", role="")
    o = r["question"]["options"][0]
    assert r["status"] == "question" and o["id"] == "li0" and "jo-park-7" in o["url"]
    out = web.post(f"/api/runs/{r['id']}/answer", json={"option": "li0"}).json()
    assert "prefill" not in out and out["id"] == r["id"]
    q = web.get(f"/api/runs/{r['id']}").json()["question"]
    assert q["kind"] == "where" and [x["label"] for x in q["options"][:-1]] == ["State College", "Oldco Capital"]
    assert web.post(f"/api/runs/{r['id']}/answer", json={"option": "where", "text": "  "}).status_code == 422
    assert web.post(f"/api/runs/{r['id']}/answer", json={"option": "where", "text": "Acme"}).status_code == 200
    again = settle(web, r["id"])
    assert again["prospect"]["linkedin"] == "jo-park-7" and again["prospect"]["company"] == "Acme"
    assert again["person"]["verdict"] in ("vouched", "confirmed"), again["headline"]

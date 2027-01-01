"""What went wrong with real people on the live site on 1 January 2027. Each case is one that happened."""
import asyncio
from datetime import date, timedelta

import pytest

from app.rules import names
from app.shapes import Claim
from app.sources import linkedin
from app.sources import page as pages
from app.steps import identity, research
from tests.test_linkedin import d, post_url
from tests.test_live import set_up, start

T = date(2027, 1, 1)
BIO = "Previously, Nadella led R&D for the Online Services Division and was vice president of the Microsoft Business Division."


def docs_of(*rows):
    return {f"P{i}": {"url": f"https://{site}/a", "title": "", "text": t, "date": day, "publisher": site, "kind": "article"} for i, (site, t, day) in enumerate(rows, 1)}


def check(docs, claims, person, company, people=()):
    got = identity.separate(identity.proven(claims, docs, person, company), docs, "", company)
    return identity.decide({"name": person, "role": "CEO", "company": company}, None, list(people), got, None, T)


def test_an_earlier_job_in_the_same_company_is_not_a_departure():
    docs = docs_of(("one.com", "Microsoft CEO Satya Nadella spoke about agents on stage in Berlin this week.", "2026-12-15"), ("two.com", "An essay from Microsoft CEO Satya Nadella explains what comes after the cloud.", "2026-12-01"),
                   ("bio.org", f"Satya Nadella is Chief Executive Officer of Microsoft. {BIO}", None), ("copy.org", f"Satya Nadella, Microsoft. {BIO}", None))
    claims = [Claim(doc="P1", status="works_there", quote="Microsoft CEO Satya Nadella spoke"), Claim(doc="P2", status="works_there", quote="Microsoft CEO Satya Nadella explains what") , Claim(doc="P2", status="works_there", quote="An essay from Microsoft CEO Satya Nadella"),
              Claim(doc="P3", status="works_there", quote="Satya Nadella is Chief Executive Officer of Microsoft."), Claim(doc="P3", status="left", quote=BIO), Claim(doc="P4", status="left", quote=BIO)]
    assert check(docs, claims, "Satya Nadella", "Microsoft")["verdict"] == "confirmed"


def test_a_job_before_this_company_is_not_a_departure():
    docs = docs_of(("one.com", "Nithin Kamath is the founder and CEO of Zerodha, a broker.", "2026-11-10"), ("data.com", "Nithin Kamath is the CEO of Zerodha. Nithin previously worked at Kamath Associates as a Partner.", None))
    claims = [Claim(doc="P1", status="works_there", quote="Nithin Kamath is the founder and CEO of Zerodha"), Claim(doc="P2", status="left", quote="Nithin previously worked at Kamath Associates as a Partner.")]
    assert check(docs, claims, "Nithin Kamath", "Zerodha", [{"name": "Nithin Kamath", "role": "CEO"}])["verdict"] == "confirmed"


@pytest.mark.parametrize("quote", ["Jo Park, formerly CMO of Acme, now runs Beta", "Jo Park has left Acme", "Former Acme CMO Jo Park opened a bakery"])
def test_real_departures_still_count(quote):
    docs = docs_of(("one.com", quote + ".", "2026-12-20"))
    assert check(docs, [Claim(doc="P1", status="left", quote=quote)], "Jo Park", "Acme")["verdict"] == "conflict"


def test_an_undated_goodbye_against_many_fresh_sources_is_a_question():
    docs = docs_of(*[(f"{s}.com", f"{w} said Acme boss Jo Park at the {s} event today.", "2026-12-10") for s, w in (("one", "Hello there everyone"), ("two", "Good numbers this year"), ("three", "We are hiring again"))], ("old.com", "Jo Park has left Acme.", None))
    claims = [Claim(doc=k, status="works_there", quote="Acme boss Jo Park") for k in ("P1", "P2", "P3")] + [Claim(doc="P4", status="left", quote="Jo Park has left Acme.")]
    r = check(docs, claims, "Jo Park", "Acme")
    assert r["verdict"] == "unclear" and "no date" in r["text"]


def test_the_sleep_company_is_not_every_page_about_sleep():
    c = "The Sleep Company"
    assert not names.names_company("A class action over a sleep app and its data breach", c)
    assert names.names_company("Priyanka Salot, Founder, The Sleep Company said", c) and names.names_company("Read on at thesleepcompany", c, "thesleepcompany.in")
    assert names.own_address("thesleepcompany.in", c) and names.own_address("boeing.com", "The Boeing Company") and not names.own_address("sleepfoundation.org", c)
    assert names.names_company("Boeing said on Monday", "The Boeing Company", "boeing.com")


@pytest.mark.parametrize("a,b,same", [("Partner Hero", "Partnerhero.com", True), ("PartnerHero", "Partner Hero", True), ("The Boeing Company", "Boeing", True), ("Acme", "Beta.com", False), ("Node.js Foundation", "Node", False)])
def test_one_company_written_differently(a, b, same):
    assert names.same_company(a, b) is same


def test_a_date_only_the_search_engine_gives_proves_nothing(web, world):
    set_up(world)
    world["blocked"] = True
    r = start(web)
    assert r["status"] == "held" and r["hooks"][0]["failed"]["gate"] == "date" and "search engine" in r["hooks"][0]["failed"]["why"]


def test_the_date_next_to_the_headline_is_found_below_a_long_menu(world):
    old = {"url": "https://shop.example/news/a", "title": "Anil Kapoor Endorses The Sleep Company Mattresses in a Campaign", "date": "2026-12-22", "via_search": True,
           "text": "Menu " * 400 + "Anil Kapoor Endorses The Sleep Company Mattresses in a Campaign\nSep 22, 2023 / 5 MIN READ\nPriyanka Salot said"}
    asyncio.run(research.confirm_dates([old], ["Priyanka Salot"]))
    assert old["date"] == "2023-09-22" and not old["unsure"]


def test_linkedins_sign_in_box_is_not_a_post():
    url = post_url("jo-park-1", 5)
    wall = "Agree & Join LinkedIn\nBy clicking Continue to join or sign in, you agree to LinkedIn’s User Agreement, Privacy Policy, and Cookie Policy.\n"
    mine = "We spent a year asking customers one question at Acme, and the answers changed our plan."
    me = {"slug": "jo-park-1", "knows_company": True}
    got = linkedin.read_post(d(url, "Jo Park", wall + mine), "Jo Park", "Acme", "", me)
    assert got and got["text"].startswith("We spent") and "Agree" not in got["title"]
    assert linkedin.read_post(d(url, "Jo Park", wall), "Jo Park", "Acme", "", me) is None
    assert linkedin.read_post(d(url, "Jo Park", "LinkedIn respects your privacy\nLinkedIn and 3rd parties use essential and non-essential cookies to show you ads."), "Jo Park", "Acme", "", me) is None


@pytest.mark.parametrize("title,body,on", [
    ("The AI Gap Is Becoming a Chasm", "Drawing on a new essay from Microsoft CEO Satya Nadella, NLW explores how costs are widening the gap.", False),
    ("Microsoft's Nadella's big bet", "We look at the news of the week.", False),
    ("Satya Nadella on open models", "Who wins?", True),
    ("Engineering after code becomes cheap", "Today's guest is Satya Nadella, Microsoft's CEO.", True),
    ("Shift change", "Host Al sits down with Satya Nadella to talk about work.", True)])
def test_a_show_about_somebody_is_not_a_show_with_them(title, body, on):
    assert research.was_on({"title": title, "text": body}, {"name": "Satya Nadella"}) is on


def test_a_true_quote_with_a_far_fetched_link_gets_no_message(web, world):
    set_up(world, LinkRead=[{"links": [{"id": "H1", "holds": False, "why": "Wanting a better bed says nothing about feedback."}]}])
    from tests.test_live import FOUND
    world["ai"]["ResearchRead"] = [{"findings": [{**FOUND, "problem_words": "", "quote": "Jo Park said the new beds are what she always wanted to build"}]}]
    world["found"]["Jo Park"] = [{**world["found"]["Jo Park"][0], "text": world["found"]["Jo Park"][0]["text"] + " Jo Park said the new beds are what she always wanted to build."}]
    r = start(web)
    assert r["status"] == "held" and r["hooks"][0]["failed"]["gate"] == "link" and "stretch" in r["hooks"][0]["failed"]["why"]


def test_reading_sixty_pages_is_not_finding_nothing(web, world):
    set_up(world, ResearchRead=[{"findings": []}])
    world["found"]["Jo Park"] = [{**world["found"]["Jo Park"][0], "url": f"https://site{i}.com/a", "title": f"Story {i}", "text": f"Acme CMO Jo Park {w}"} for i, w in enumerate(["opened a shop in Oslo on Monday with forty guests and a band.", "judged a baking contest for schools near the river last week.", "told students how her first job in print went, years before the web.", "walked the coast path for charity and raised money for boats."])]
    r = start(web)
    assert r["status"] == "held" and "were read" in r["question"]["text"] and "Nothing public" not in r["question"]["text"]


def test_the_dashboard_survives_every_reason(web, world):
    from tests.test_live import FOUND
    set_up(world, LinkRead=[{"links": [{"id": "H1", "holds": False, "why": "It says nothing about feedback."}]}])
    world["ai"]["ResearchRead"] = [{"findings": [{**FOUND, "problem_words": "", "quote": "Jo Park said the new beds are what she always wanted to build"}]}]
    world["found"]["Jo Park"] = [{**world["found"]["Jo Park"][0], "text": world["found"]["Jo Park"][0]["text"] + " Jo Park said the new beds are what she always wanted to build."}]
    start(web)
    got = web.get("/api/stats")
    assert got.status_code == 200 and ["Too far from what you sell", 1] in got.json()["turned_down"]

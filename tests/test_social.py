"""Posts on X, Instagram and Facebook: whose they are, when they were written, and which ones stay out."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app.sources import apis, social
from tests.test_linkedin import SAID
from tests.test_live import FOUND, set_up, start

WORDS = "At Acme we read every comment by hand for a year and never saw the pattern in them."


def x_url(who, days):
    ms = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp() * 1000)
    return f"https://x.com/{who}/status/{(ms - 1288834974657) << 22}"


def read(url, title="", body=WORDS, company="Acme", site="acme.com"):
    return social.read(apis.doc("article", url, title, body, via_search=True), "Jo Park", company, site)


def test_the_address_says_when_it_was_written():
    d = read(x_url("jopark", 12), "Jo Park on X")
    assert d["kind"] == "post" and not d["unsure"] and abs((date.today() - date.fromisoformat(d["date"])).days - 12) <= 1
    assert social.written_on("https://www.instagram.com/p/B_uf9dmAGPw/") == "2020-05-03"
    assert social.written_on("https://x.com/jack/status/20") is None


@pytest.mark.parametrize("url,title,body,kind", [
    (x_url("acme", 5), "Acme on X", "We just opened a second support centre in Austin, with forty people.", "article"),
    ("https://www.facebook.com/acmehq/posts/123", "Acme", "We just opened a second support centre in Austin, with forty people.", "article"),
    ("https://www.instagram.com/some.event/p/B_uf9dmAGPw/", "An event", "Jo Park of Acme spoke here today about what customers really say.", "article"),
    (x_url("jopark", 5), "Jo Park on X", "Lovely weekend by the sea with the whole family, see you all on Monday.", None),
    ("https://www.instagram.com/jo.park/p/B_uf9dmAGPw/", "Jo Park on Instagram", WORDS, None),
    ("https://www.facebook.com/jo.park.5/posts/123", "Jo Park", WORDS, None),
    ("https://www.instagram.com/acme/", "Acme", WORDS, None),
    (x_url("acmefans", 5), "Acme fans on X", "We really love everything about these things, forty of them already.", None),
    (x_url("joparker", 5), "Joe Parker on X", "I had a very long day and there is nothing much to say about it.", None),
    (x_url("jopark", 5), "Jo Park on X", "Log in to X to see what is happening at Acme and everywhere else right now.", None)])
def test_whose_post_counts(url, title, body, kind):
    d = read(url, title, body)
    assert (d and d["kind"]) == kind


def test_a_post_on_x_can_be_the_reason_and_is_never_opened(web, world):
    set_up(world, ResearchRead=[{"findings": []}])
    url = x_url("jopark", 9)
    asked = world["found"]
    asked["Jo Park Acme"] = asked.get("Jo Park Acme", []) + [{"url": url, "title": "Jo Park on X", "text": SAID + " at Acme."}]
    r = start(web)
    assert any(d["publisher"] == "X" and d["kind"] == "post" for d in r["docs"].values()), r["docs"]
    assert not any("x.com/" in u for u in world["opened"])

"""Leave, a sale of the company, rivals, and sources in another language."""
from datetime import date

import pytest

from app import seller
from app.rules import dates, drafts, situation
from tests.test_attacks import CTX

T = date(2026, 12, 1)
doc = lambda text, title="News", days=10, kind="article", url="https://n.com/1": {"kind": kind, "title": title, "text": text, "url": url, "date": dates.ago(days, T) if days is not None else None}


@pytest.mark.parametrize("text,away", [
    ("Jo Park is on leave until March. Acme has named a stand-in.", True), ("While Jo Park is on parental leave, Ann Lee runs marketing at Acme.", True), ("Jo Park of Acme is taking a sabbatical.", True), ("Jo Park is currently on extended leave from Acme.", True),
    ("Jo Park of Acme explained the company's parental leave policy.", False), ("Jo Park returned from maternity leave and leads marketing at Acme.", False), ("Ann Lee is on leave. Jo Park works at Acme.", False), ("Jo Park of Acme says employees on leave keep their pay.", False)])
def test_somebody_away_is_noticed(text, away):
    assert bool(situation.away({"D1": doc(text)}, "Jo Park", "Acme", T)) is away


def test_old_leave_or_a_later_return_doesnt_count():
    gone = "Jo Park is on leave from Acme."
    assert not situation.away({"D1": doc(gone, days=300)}, "Jo Park", "Acme", T)
    assert not situation.away({"D1": doc(gone, days=90), "D2": doc("Jo Park is back from leave at Acme.", days=10)}, "Jo Park", "Acme", T)
    assert "leave" not in str(situation.away({"D1": doc(gone)}, "Jo Park", "Acme", T))


@pytest.mark.parametrize("title,what", [
    ("Globex acquires Acme for $2 billion", "was bought"), ("Acme acquired by Globex", "was bought"), ("Acme to be acquired by Globex", "was bought"), ("Globex completes acquisition of Acme", "was bought"), ("Acme and Globex to merge", "merged"), ("Globex merges with Acme", "merged"),
    ("Acme acquires Globex", None), ("Acme completes acquisition of Globex", None), ("Globex buys Acme's warehouse unit", None), ("Globex in talks to acquire Acme", None), ("Globex buys 5% stake in Acme", None), ("Acme acquired 300 new customers", None), ("Could Globex buy Acme?", None)])
def test_a_sale_of_the_company(title, what):
    got = situation.deal({"D1": doc("x", title)}, "Acme", "acme.com", T)
    assert (got or {}).get("what") == what


def test_company_news_from_before_the_sale_is_turned_down():
    h = lambda kind, d: {"kind": kind, "failed": None, "pasted": False, "date": d, "gates": [{"key": "era", "ok": True, "label": ""}], "points": {"total": 80}, "level": 1}
    a, b, c = h("their_company", "2026-08-01"), h("own_words", "2026-08-01"), h("their_team", "2026-11-20")
    situation.before_the_deal([a, b, c], {"what": "was bought", "date": "2026-10-01"})
    assert a["failed"]["gate"] == "era" and not b["failed"] and not c["failed"]


def test_rivals_are_found_by_code_and_by_the_ai():
    s = seller.ready("loopback")
    makes, uses = situation.rivals([], {"D1": doc("At Acme we use Qualtrics for every survey.")}, s, "Acme", "", T)
    assert uses["product"] == "Qualtrics" and not makes
    assert situation.rivals([], {"D1": doc("Acme is nothing like Qualtrics.")}, s, "Acme", "", T) == (None, None)
    claim = {"doc": "D1", "quote": "Acme sells software that ranks customer feedback", "product": "Acme Voice", "relation": "makes"}
    assert situation.rivals([claim], {"D1": doc("Acme sells software that ranks customer feedback for banks.")}, s, "Acme", "", T)[0]
    assert situation.rivals([claim], {"D1": doc("Something else about Acme entirely.")}, s, "Acme", "", T) == (None, None)


def test_a_message_never_names_a_rival_or_quotes_a_translation():
    s = [{"text": "You said “the same requests” come in every week.", "source": "H1"}, {"text": "We're better than Qualtrics at this.", "source": None}]
    bad = {c["key"] for c in drafts.check("email", "requests", s, {**CTX, "rivals": ["Qualtrics"], "translated": True}) if not c["ok"]}
    assert {"rival", "translated"} <= bad


@pytest.mark.parametrize("text,foreign", [("Jede Woche lesen wir hunderte Kommentare von Kunden und niemand weiß warum", True), ("私たちは毎週、何百ものコメントを読んでいます", True), ("Nous lisons chaque semaine des centaines de commentaires de clients", True),
                                          ("We read hundreds of comments every week and nobody knows why", False), ("New service centre planned for Lisbon", False)])
def test_other_languages(text, foreign):
    assert situation.foreign(text, text if foreign else "This is a page in English about the company and what it does for the people there.") is foreign


def follow(web, case, want):
    import time
    r = web.post("/api/runs", json={"case": case}).json()
    for _ in range(200):
        r = web.get(f"/api/runs/{r['id']}").json()
        if r["status"] in want:
            return r
        assert r["status"] in ("queued", "working"), (r["status"], r["headline"])
        time.sleep(.05)
    raise AssertionError(r["status"])


def test_the_german_example(web):
    r = follow(web, "german", ("ready",))
    top = next(h for h in r["hooks"] if h["id"] == r["pick"])
    assert top["english"] and r["changed"]["what"] == "was bought" and r["uses"]["product"] == "Echolyt"
    old = next(h for h in r["hooks"] if h["headline"] == "Plans a second service centre")
    assert "before the company was bought" in old["failed"]["why"]
    for ch in ("email", "li_note", "li_message", "call"):
        web.post(f"/api/runs/{r['id']}/write", json={"channel": ch})
        import time; time.sleep(.5)
        d = web.get(f"/api/runs/{r['id']}").json()["drafts"][ch]
        assert all(c["ok"] for c in d["checks"]), (ch, [c for c in d["checks"] if not c["ok"]])


def test_the_away_example_is_held_and_says_nothing_private(web):
    r = follow(web, "away", ("question",))
    assert r["question"]["kind"] == "away" and "on leave" not in str(r)
    assert web.post(f"/api/runs/{r['id']}/answer", json={"option": "hold"}).status_code == 200
    r = web.get(f"/api/runs/{r['id']}").json()
    assert r["status"] == "held" and r["watch"]["on"]
    r = follow(web, "away", ("question",))
    web.post(f"/api/runs/{r['id']}/answer", json={"option": "back"})
    import time; time.sleep(1)
    r = web.get(f"/api/runs/{r['id']}").json()
    assert r["status"] == "ready" and all(c["ok"] for c in r["drafts"][r["channel"]]["checks"]), r["headline"]

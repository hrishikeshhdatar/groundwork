"""Who to write to first, several people at one company, natural wording, and the plain version."""
import pytest

from app import engine, main
from app.rules import drafts
from app.steps import draft
from tests.test_attacks import CTX


def hook(points, kind="own_words", quote="we read every ticket by hand on Fridays", fresh=20, **k):
    return {"id": "H1", "headline": k.pop("headline", "Tickets by hand"), "quote": quote, "url": k.pop("url", "https://a.com/1"), "level": 1, "kind": kind, "when": "3 weeks ago", "relevance": "direct", "fit": "names_it", "failed": None,
            "points": {"total": points, "freshness": fresh}, **k}


def run(i, name, company, points=None, status="ready", **k):
    h = hook(points, **k) if points else None
    return {"id": i, "created": 1000 + ord(i), "mode": "live", "status": status, "headline": "", "prospect": {"name": name, "company": company, "role": "", "email": ""}, "person": None, "hooks": [h] if h else [], "pick": "H1" if h else None, "drafts": {}}


def test_a_list_is_ranked_by_strength_and_a_colleague_waits(monkeypatch):
    monkeypatch.setattr(main, "brief", lambda r: {"id": r["id"]})
    runs = [run("a", "Ann Lee", "Acme", 70), run("b", "Bo Ray", "Acme Inc", 90), run("c", "Cy Fox", "Zed", 60), run("d", "Di Orr", "Yew", status="held"), run("e", "Ed Poe", "Xen", status="question")]
    out = main.ranked(runs)
    assert [(x["id"], x["rank"]) for x in out] == [("b", 1), ("c", 2), ("a", 3), ("d", None), ("e", None)]
    assert "Bo Ray" in out[2]["rank_why"] and "their own words" in out[0]["rank_why"].lower() and out[3]["rank_why"] == "No reason yet" and "answer" in out[4]["rank_why"]


def test_equal_points_go_to_the_fresher_reason(monkeypatch):
    monkeypatch.setattr(main, "brief", lambda r: {"id": r["id"]})
    assert [x["id"] for x in main.ranked([run("a", "Ann Lee", "Acme", 70, fresh=5), run("b", "Bo Ray", "Zed", 70, fresh=20)])] == ["b", "a"]


def test_the_same_reason_is_noticed():
    assert engine.same_reason(hook(70), hook(60, headline="Something else", url="https://b.com"))
    assert not engine.same_reason(hook(70), hook(60, quote="our onboarding takes nine weeks", headline="Slow onboarding", url="https://a.com/1"))


@pytest.mark.parametrize("before,after", [
    ("You are running the team and do not have time.", "You're running the team and don't have time."), ("I cannot tell.", "I can't tell."), ("They know who you are.", "They know who you are."), ("How good you are at it.", "How good you are at it."),
    ("You said “we are not ready”, and that is fair.", "You said “we are not ready”, and that's fair."), ("Is that what you are?", "Is that what you are?"), ("DO NOT", "Don't")])
def test_it_talks_in_contractions(before, after):
    assert drafts.spoken(before) == after


@pytest.mark.parametrize("line,bad", [
    ("Your ad states that the team is growing.", True), ("This creates a few communication challenges.", True), ("Loopback reads feedback and shows what to fix.", False),
    ("I'd guess the day team then ends up phoning to ask what a note means.", False), (" ".join(["word"] * 30) + ".", True)])
def test_stiff_writing_is_sent_back_but_never_blocks(line, bad):
    s = [{"text": "You said you were sending the same requests every week.", "source": "H1"}, {"text": line, "source": None}]
    checks = {c["key"]: c for c in drafts.check("email", "requests", s, CTX)}
    assert checks["natural"]["ok"] is not bad and not checks["natural"]["hard"]


def test_guesses_are_worded_differently_across_a_list():
    used = {draft.opener(n, "email") for n in ["Jo Park", "Ann Lee", "Bo Ray", "Cy Fox", "Di Orr", "Ed Poe", "Flo Kay", "Gus Lim"]}
    assert len(used) >= 4 and all(drafts._HEDGE.search(x) for x in draft.GUESSES)


def test_the_plain_version_is_marked_by_the_same_rules():
    body = "Hi Jane,\n\nI hope this email finds you well. I was impressed by your work at Acme. We helped Globex cut costs by 40%.\n\nBest,\nAarav"
    parts = drafts.faults(body, CTX)
    why = {p["text"]: p["why"] for p in parts}
    assert why["Hi Jane,"] is None and why["I was impressed by your work at Acme."] and "no source" in why["We helped Globex cut costs by 40%."] and "Worn out" in why["I hope this email finds you well."]


def test_the_plain_version_needs_a_key_or_says_so(web):
    r = web.post("/api/runs", json={"case": "their_words"}).json()
    import time
    for _ in range(100):
        if web.get(f"/api/runs/{r['id']}").json()["status"] == "ready":
            break
        time.sleep(.05)
    got = web.post(f"/api/runs/{r['id']}/plain", json={})
    assert got.status_code in (200, 422, 503)


def test_words_far_from_the_persons_name_arent_theirs():
    from datetime import date
    from app import seller
    from app.rules import dates
    from app.steps import research
    q = "we read every support ticket by hand and never see the pattern"
    far = f"Jo Park works at Acme. {'Other people said other things here. ' * 60} {q}. The end of a long page about Acme."
    f = {"doc": "D1", "quote": q, "kind": "own_words", "headline": "Tickets by hand", "functions": ["marketing"], "problem_id": "support_themes", "problem_words": "support ticket", "sensitive": "none", "earlier_job": False, "years_ago": False, "why": "x"}
    who = {"name": "Jo Park", "role": "CMO", "company": "Acme", "functions": ["marketing"], "website": "acme.com"}
    def judge(text):
        d = {"kind": "article", "url": "https://n.com", "title": "How teams work", "publisher": "N", "text": text, "date": dates.ago(20, date.today())}
        return research.judge([f], {"D1": d}, who, seller.ready("loopback"), date.today())[0]
    assert judge(far)["failed"]["gate"] == "who"
    assert judge(f"{q}. — Jo Park, CMO, Acme")["failed"] is None

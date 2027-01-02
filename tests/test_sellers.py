"""What you sell: ready-made sellers, your own, or none. A run keeps the one it started with."""
import pytest

from app import cases, db, seller
from tests.conftest import settle
from tests.test_live import set_up

OWN = {"company": "Tidy", "sender": "Mo", "one_line": "Tidy sorts invoices.", "problems": [{"id": "x", "name": "Late invoices", "functions": ["finance"], "signals": ["late"]}]}
JO = {"name": "Jo Park", "role": "Chief Marketing Officer", "company": "Acme", "website": "acme.com"}


def test_the_same_person_gets_another_message_for_another_seller(web):
    a = settle(web, web.post("/api/runs", json={"case": "quiet"}).json()["id"])
    b = settle(web, web.post(f"/api/runs/{a['id']}/again", json={"value": "hiring"}).json()["id"])
    assert (a["status"], b["status"]) == ("ready", "ready") and (a["seller"]["company"], b["seller"]["company"]) == ("Loopback", "Shortlane")
    pick = lambda r: next(h["headline"] for h in r["hooks"] if h["id"] == r["pick"])
    assert "Hiring someone" in pick(a) and "Lisbon" in pick(b)
    assert not [c for ch in b["drafts"].values() for c in ch["checks"] if not c["ok"]]
    assert web.post(f"/api/runs/{a['id']}/again", json={"value": "finance"}).status_code == 422  # No AI here, and no answers written for it.
    assert web.get(f"/api/runs/{a['id']}").json()["status"] == "ready"


@pytest.mark.parametrize("ch", ["email", "li_note", "li_message", "call"])
def test_every_message_of_the_second_seller_passes(web, ch):
    r = settle(web, web.post("/api/runs", json={"case": "other_seller", "channel": ch}).json()["id"])
    assert not [c for c in r["drafts"][ch]["checks"] if not c["ok"]]


def test_examples_always_sell_what_they_were_written_for(web):
    web.post("/api/seller/pick", json={"value": "finance"})
    r = settle(web, web.post("/api/runs", json={"case": "their_words"}).json()["id"])
    assert r["seller"]["company"] == "Loopback" and r["status"] == "ready"


def test_changing_the_seller_leaves_old_runs_alone(web, world):
    set_up(world)
    rid = web.post("/api/runs", json={"prospect": JO}).json()["id"]
    assert settle(web, rid)["status"] == "ready"
    web.put("/api/seller", json=OWN)
    assert db.get_run(web.cookies["desk"], rid)["seller"]["company"] == "Loopback" and web.get("/api/boot").json()["pick"] == "own"
    world["prompts"].clear()
    web.post(f"/api/runs/{rid}/write", json={"channel": "email", "text": "Shorter please"})
    settle(web, rid)
    assert world["prompts"] and not any("Tidy" in s for s, _ in world["prompts"])


def test_skipping_it_judges_and_writes_without_a_product(web, world):
    set_up(world, DraftWritten=[{"subject": "wrong audience", "sentences": [
        {"text": "You said the positioning reached the wrong audience.", "source": "H1"}, {"text": "We help teams with that.", "source": None}, {"text": "What told you first?", "source": None}]}])
    web.post("/api/seller/pick", json={"value": "none"})
    r = settle(web, web.post("/api/runs", json={"prospect": JO, "channel": "email"}).json()["id"])
    assert r["seller"]["company"] == "" and r["pick"] and not any("you sell" in g["label"] for h in r["hooks"] for g in h["gates"])
    assert any("Not given" in s for s, _ in world["prompts"]) and not any("Loopback" in s + p for s, p in world["prompts"])
    if r["drafts"]:
        assert any(c["key"] == "no_pitch" and not c["ok"] for c in r["drafts"]["email"]["checks"])


def test_your_own_has_to_be_described_first(web):
    assert web.post("/api/seller/pick", json={"value": "own"}).status_code == 422
    assert web.post("/api/seller/pick", json={"value": "nonsense"}).status_code == 422
    for gone in ("company", "sender", "one_line", "problems"):
        assert web.put("/api/seller", json={**OWN, gone: [] if gone == "problems" else " "}).status_code == 422
    assert web.put("/api/seller", json=OWN).status_code == 200
    b = web.get("/api/boot").json()
    assert b["pick"] == "own" and [s["id"] for s in b["sellers"]] == ["routine", "loopback", "hiring", "finance", "own"]
    web.post("/api/seller/pick", json={"value": "hiring"})
    assert web.get("/api/boot").json()["seller"]["company"] == "Tidy"  # Choosing another one doesn't throw yours away.


def test_a_seller_saved_before_there_was_a_choice_still_counts():
    old = seller.clean(OWN)
    assert seller.chosen(old)["company"] == "Tidy" and seller.chosen({**seller.default()})["company"] == "Loopback" and seller.chosen(None)["id"] == "loopback"


def test_the_made_up_sellers_are_complete():
    from app.rules.names import FUNCTIONS
    for sid in seller.READY:
        s = seller.ready(sid)
        assert s["one_line"].startswith(s["company"]) and all(p["signals"] and set(p["functions"]) <= set(FUNCTIONS) for p in s["problems"]) and s["weights"]["enough"] == 60
    assert all(c.get("seller", "loopback") in seller.READY for c in cases.CASES.values())


def test_a_place_in_the_headline_counts_as_sourced(web):
    r = settle(web, web.post("/api/runs", json={"case": "other_seller", "channel": "email"}).json()["id"])
    say = lambda place: next(c for c in web.post(f"/api/runs/{r['id']}/check", json={"subject": "the new office", "text": f"You are running the new Larkfield Pay office during its first months. Are you hiring in {place} yet?"}).json()["checks"] if c["key"] == "invented")
    assert say("Lisbon")["ok"] and not say("Madrid")["ok"]


def test_being_on_a_panel_is_no_reason_on_its_own():
    from app.steps.research import says_something
    who = {"name": "Meera Nair", "role": "Head of Customer Support", "company": "Larkfield Pay"}
    assert not says_something({"quote": "On the panel: Meera Nair, Head of Customer Support, Larkfield Pay"}, who)
    assert says_something({"quote": "Meera Nair, Head of Customer Support at Larkfield Pay, will run the new office during its first months"}, who)


def test_a_stray_letter_never_reaches_a_prospect():
    from app.steps.draft import stray
    assert stray("a ranked shortlist, with目 the reason for each place.", "English only") == "a ranked shortlist, with the reason for each place."
    assert stray("You spoke at Café Zürich – “well”, José.", "x") == "You spoke at Café Zürich – “well”, José."
    assert stray("You run 目黒 now, right?", "She runs 目黒") == "You run 目黒 now, right?" and stray("आप नया दफ़्तर चला रही हैं।", "x").startswith("आप")


def test_the_sample_company_fills_the_form_and_can_be_saved(web):
    s = web.get("/api/seller/example").json()
    assert s["company"] == "Replydesk" and len(s["problems"]) == 3 and not s["proofs"]  # A made-up company has no results to claim.
    assert web.get("/api/boot").json()["seller"] is None  # Looking at it saves nothing.
    assert web.put("/api/seller", json=s).status_code == 200
    assert web.get("/api/boot").json()["pick"] == "own"


def test_the_broad_product_covers_most_departments():
    from app.rules import names
    from app.seller import READY
    for _, s in READY.values():
        assert {f for p in s["problems"] for f in p["functions"]} <= set(names.FUNCTIONS)
    assert len({f for p in READY["routine"][1]["problems"] for f in p["functions"]}) >= 12


def test_a_short_linkedin_message_names_the_sender_and_is_not_asked_to_guess():
    from app.seller import READY
    from app.steps import draft
    s = READY["routine"][1]
    assert "At Tasklantern, we" in draft.system("li_message", {**s, "proofs": [], "never_say": []}, None)
    hook = {"id": "H1", "kind": "their_team", "when": "9 days ago", "quote": "We answer tickets by hand.", "said": False, "why": "x", "problem": ""}
    who = {"name": "Meera Nair", "role": "Head of Customer Support", "company": "Larkfield Pay"}
    assert "If you guess" not in draft.prompt("li_message", who, hook)
    assert "If you guess" in draft.prompt("li_message", who, hook, sells=False) and "If you guess" in draft.prompt("email", who, hook)

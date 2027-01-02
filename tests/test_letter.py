"""The greeting, the signature and the subject line. Code adds them, so they can't be wrong or missing."""
import pytest

from app.rules import drafts
from app.steps import draft
from tests.test_live import set_up, start
from tests.test_rules import CTX, GOOD

ME = {"sender": "Aarav", "company": "Loopback", "signature": "Business Development\n12 MG Road, Goa"}


@pytest.mark.parametrize("name,hello", [("Johanna Jackman", "Hi Johanna,"), ("Dr. Meera Nair", "Hi Meera,"), ("K V Kamath", "Hi K V Kamath,"), ("KV Kamath", "Hi KV Kamath,"), ("Jo Park", "Hi Jo,"),
                                        ("J.R. Smith", "Hi J.R. Smith,"), ("Anne-Marie Roth", "Hi Anne-Marie,"), ("José Ruiz", "Hi José,"), ("", "")])
def test_the_greeting(name, hello):
    assert drafts.frame("email", name, ME)["hello"] == hello


def test_an_email_has_every_part_in_order():
    lines = [{"text": t} for t in ("You said one.", "I'd guess two.", "At Loopback, we do three.", "Would that help?")]
    assert drafts.whole("email", lines, drafts.frame("email", "Jo Park", ME)) == (
        "Hi Jo,\n\nYou said one.\n\nI'd guess two. At Loopback, we do three.\n\nWould that help?\n\nBest,\nAarav\nLoopback\nBusiness Development\n12 MG Road, Goa\n\n" + drafts.OPT_OUT)
    assert drafts.whole("li_note", lines[:1], drafts.frame("li_note", "Jo Park", ME)) == "Hi Jo, You said one."
    assert drafts.frame("call", "Jo Park", ME) == {"hello": "", "bye": [], "out": ""}


def test_a_greeting_from_the_ai_isnt_doubled():
    say = lambda *ts: [s["text"] for s in draft.bare([{"text": t, "source": None} for t in ts])]
    assert say("Hi Jo, you said one.", "Would it help?", "Best, Aarav") == ["You said one.", "Would it help?"]
    assert say("Hi Jo,", "You said one.") == ["You said one."] and say("Hiring is slow.") == ["Hiring is slow."]
    assert say("You said one.", "Best of both?") == ["You said one.", "Best of both?"]


@pytest.mark.parametrize("subject,bad", [("Repeat requests from depot staff", None), ("Hello", "subject_topic"), ("An idea for you", "subject_topic"), ("Re: depot requests", "subject"), ("The same requests that depot staff send every week", "subject"), ("", "subject")])
def test_the_subject_says_what_its_about(subject, bad):
    failed = {c["key"] for c in drafts.check("email", subject, GOOD, CTX) if not c["ok"] and c["key"].startswith("subject")}
    assert failed == ({bad} if bad else set())


def test_what_leaves_the_app_is_the_whole_message(web, world):
    set_up(world)
    r = start(web)
    d = r["drafts"]["email"]
    assert d["full"].startswith("Hi Jo,\n\n") and "Best,\nAarav\nLoopback" in d["full"]
    web.post(f"/api/runs/{r['id']}/approve", json={})
    assert "Hi Jo," in web.get("/api/export.csv").text and drafts.OPT_OUT in web.get("/api/export.csv").text


QUOTE = {"H1": "As a support leader, one thing you try and avoid is the need to rip out your helpdesk solution unless there are very obvious benefits."}


@pytest.mark.parametrize("first,ok", [("You wrote about using your own technology to transform customer support.", False), ("You said you'd only rip out a helpdesk for very obvious benefits.", True)])
def test_a_topic_is_not_a_detail(first, ok):
    lines = [{"text": first, "source": "H1"}, *GOOD[1:]]
    c = next(c for c in drafts.check("email", "Ripping out a helpdesk", lines, {**CTX, "evidence": {**CTX["evidence"], **QUOTE}}) if c["key"] == "detail")
    assert c["ok"] is ok


def test_a_guess_from_nowhere_is_written_again(web, world):
    from tests.test_live import COLD, DRAFT
    set_up(world, ColdRead=[{**COLD, "guess_unrelated": True, "pointless_question": True}, COLD], DraftWritten=[DRAFT])
    r = start(web)
    assert r["drafts"]["email"]["rewrites"] == 1 and all(c["ok"] for c in r["drafts"]["email"]["checks"] if c["key"].startswith("cold"))
    assert any("doesn't follow from the first sentence" in p for _, p in world["prompts"])


def test_a_made_up_product_is_signed_with_your_own_name(web, world):
    set_up(world)
    assert web.put("/api/me", json={"value": "Hrishikesh <b>"}).json()["signs"] == "Hrishikesh b"
    web.put("/api/me", json={"value": "Hrishikesh"})
    assert "Best,\nHrishikesh\nLoopback" in start(web)["drafts"]["email"]["full"]


def test_nobody_signs_with_a_blank():
    assert drafts.frame("email", "Jo Park", {"sender": "", "company": ""})["bye"] == []


@pytest.mark.parametrize("role,runs", [("Founder", "run the company"), ("Chairman, MD & CEO", "run the company"), ("Vice President, Support", "lead a department"), ("VP Customer Support", "lead a department"), ("Chief People Officer", "lead a department"), ("Support Analyst", "")])
def test_the_guess_is_on_their_level(role, runs):
    assert runs in draft._level({"role": role, "functions": []}) and bool(draft._level({"role": role})) is bool(runs)


def test_exaggeration_is_noticed():
    lines = [GOOD[0], {"text": "I imagine reading every single job application takes up your whole week.", "source": None}, *GOOD[2:]]
    assert "calm" in {c["key"] for c in drafts.check("email", "Repeat requests", lines, CTX) if not c["ok"]}


def test_a_slogan_is_no_reason(web, world):
    from tests.test_live import FOUND
    set_up(world, ResearchRead=[{"findings": [{**FOUND, "says": "belief"}]}])
    r = start(web)
    assert r["status"] == "held" and "belief or a slogan" in r["hooks"][0]["failed"]["why"]


def test_a_missing_signature_can_be_added_on_the_message(web, world):
    set_up(world)
    web.post("/api/seller/pick", json={"value": "none"})
    r = start(web)
    ch = r["channel"]
    assert not r["drafts"][ch]["frame"]["bye"]
    assert web.post(f"/api/runs/{r['id']}/sign", json={"value": " "}).status_code == 422
    r = web.post(f"/api/runs/{r['id']}/sign", json={"value": "Hrishikesh"}).json()
    assert r["drafts"]["email"]["frame"]["bye"] == ["Best,", "Hrishikesh"] and web.get("/api/boot").json()["signs"] == "Hrishikesh"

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

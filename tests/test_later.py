"""Watching, profiles, style, lessons, replies, usage and the accuracy page."""
import time
from datetime import date

from app import marks, profile, seller
from app.steps import draft
from tests.test_live import set_up, start
from tests.test_situation import follow

PROFILE = """Contact
+91 98200 00000 (Mobile)
neha@example.com
www.linkedin.com/in/neha-
kulkarni-42b1 (LinkedIn)
Top Skills
Zendesk
Neha Kulkarni
Support Team Lead at Brightpay
Pune, Maharashtra, India
Summary
We tag every ticket by hand and still can't say which problem costs us the most.
Experience
Brightpay
2 years 4 months
Support Team Lead
January 2026 - Present (1 year)
Pune
I moved the team from email to chat in six weeks.
Support Specialist
October 2024 - January 2026 (1 year 4 months)
OldCo
Agent
May 2022 - September 2024 (2 years 5 months)
I read 200 complaints a day.
Education
Pune University"""


def test_a_linkedin_profile_keeps_only_the_job_of_today():
    p = profile.read(PROFILE, date(2027, 1, 1))
    assert (p["name"], p["role"], p["company"], p["since"]) == ("Neha Kulkarni", "Support Team Lead", "Brightpay", "January 2026")
    assert "tag every ticket" in p["note"] and "email to chat" in p["note"]
    assert not any(x in p["note"] for x in ("98200", "neha@", "OldCo", "200 complaints", "linkedin.com", "Pune University"))
    assert profile.says(p["note"]) == {"date": "2027-01-01", "name": "Neha Kulkarni", "role": "Support Team Lead", "company": "Brightpay"}
    assert profile.read("Experience\nsomething else") is None and profile.read("") is None


def test_a_file_that_isnt_a_profile_is_refused(web):
    assert web.post("/api/profile", content=b"hello").status_code == 422
    assert web.post("/api/profile", content=b"%PDF-1.4 broken").status_code == 422


def test_somebody_without_a_reason_is_watched_and_can_be_looked_at_again(web):
    r = follow(web, "nothing", ("held",))
    w = web.get("/api/watch").json()
    assert [x["id"] for x in w] == [r["id"]] and not w[0]["due"]
    web.post(f"/api/runs/{r['id']}/unwatch", json={})
    assert web.get("/api/watch").json() == []
    web.post(f"/api/runs/{r['id']}/watch", json={})
    new = web.post(f"/api/runs/{r['id']}/look", json={}).json()["id"]
    for _ in range(200):
        n = web.get(f"/api/runs/{new}").json()
        if n["status"] == "held":
            break
        time.sleep(.05)
    assert n["looked"]["new"] == 0 and n["watch"]["n"] == 2
    assert [x["id"] for x in web.get("/api/watch").json()] == [new]


def test_a_turned_down_draft_teaches_the_next_one(web):
    r = follow(web, "their_words", ("ready",))
    web.post(f"/api/runs/{r['id']}/reject", json={"text": "Too long and too polite"})
    assert web.get("/api/boot").json()["learned"][0]["text"] == "Too long and too polite"
    web.put("/api/style", json={"style": ["hey, quick one: how do you lot count tickets these days?", "short"]})
    assert len(web.get("/api/boot").json()["style"]) == 1
    web.post("/api/seller/pick", json={"value": "hiring"})
    b = web.get("/api/boot").json()
    assert b["style"] and b["learned"] and b["pick"] == "hiring"
    web.put("/api/style", json={"forget": 0})
    assert web.get("/api/boot").json()["learned"] == []


def test_style_and_lessons_reach_the_writer():
    s = {**seller.ready("loopback"), "style": ["hey, quick one"], "learned": [{"text": "Too long"}]}
    out = draft.system("email", s, None)
    assert "quick one" in out and "Too long" in out and "Take no facts" in out


def test_replies_are_counted_by_the_kind_of_reason(web):
    r = follow(web, "their_words", ("ready",))
    assert web.post(f"/api/runs/{r['id']}/reply", json={"value": "yes"}).status_code == 422
    web.post(f"/api/runs/{r['id']}/approve", json={})
    assert web.post(f"/api/runs/{r['id']}/reply", json={"value": "maybe"}).status_code == 422
    web.post(f"/api/runs/{r['id']}/reply", json={"value": "yes"})
    got = web.get("/api/stats").json()["replies"]
    assert (got["sent"], got["answered"], got["yes"]) == (1, 1, 1) and len(got["by"]) == 1
    web.post(f"/api/runs/{r['id']}/reply", json={"value": ""})
    assert web.get("/api/stats").json()["replies"]["sent"] == 0


def test_their_own_profile_settles_a_missing_source(web, world):
    set_up(world)
    world["found"]["Jo Park"] = []
    world["ai"]["IdentityRead"] = [{"claims": []}]
    note = "LinkedIn profile saved on " + date.today().strftime("%-d %B %Y") + ".\nJo Park, Chief Marketing Officer at Acme.\nAbout: We kept selling to the wrong audience for a year."
    r = start(web, note=note)
    assert r["person"]["verdict"] == "confirmed" and ("LinkedIn" in r["person"]["text"] or r["person"]["sources"] >= 2)


def test_the_accuracy_page_counts_every_line(web):
    m = web.get("/api/marks").json()
    assert m["of"] == sum(g["of"] for g in m["groups"]) == m["first"]["of"] and m["right"] >= m["of"] - 3
    assert m == marks.score()

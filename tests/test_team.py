"""Accounts, roles, CRM, learning from replies, lists on the server, and somebody nearer to the problem."""
import asyncio
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config, crm, db, engine, guard, later, learn, team
from app.main import app
from app.rules.score import DEFAULT_WEIGHTS
from tests.conftest import settle
from tests.test_live import P, set_up, start

H = {"X-Groundwork": "1"}
PW = "correct horse 9"
n = iter(range(10 ** 6))


@pytest.fixture(autouse=True)
def clean():
    db.q("DELETE FROM uses")
    guard._recent.clear()
    yield


@pytest.fixture
def people():
    """An admin, a manager and a rep of one team, each in their own browser."""
    opened = []

    def browser():
        c = TestClient(app, headers=H)
        c.__enter__()
        opened.append(c)
        return c
    boss = browser()
    i = next(n)
    assert boss.post("/api/team/start", json={"team": "Acme Sales", "name": "Ada", "email": f"ada{i}@x.com", "password": PW}).status_code == 200
    out = {"admin": boss, "browser": browser}
    for role in ("manager", "rep"):
        path = boss.post("/api/team/invite", json={"role": role}).json()["path"]
        c = browser()
        assert c.post("/api/team/join", json={"code": path.split("/")[-1], "name": role.title(), "email": f"{role}{i}@x.com", "password": PW}).status_code == 200
        out[role] = c
    yield out
    for c in opened:
        c.__exit__(None, None, None)


def ready(c):
    rid = c.post("/api/runs", json={"case": "their_words"}).json()["id"]
    r = settle(c, rid)
    assert r["status"] == "ready"
    return rid


# Roles --------------------------------------------------------------------------------------

def test_a_visitor_needs_no_account(web):
    assert web.get("/api/boot").json()["me"] is None
    rid = ready(web)
    assert web.post(f"/api/runs/{rid}/approve", json={}).json()["status"] == "approved"
    assert web.get("/api/team").status_code == 401


def test_a_rep_asks_and_a_manager_approves(people):
    rep, boss = people["rep"], people["manager"]
    rid = ready(rep)
    r = rep.post(f"/api/runs/{rid}/approve", json={}).json()
    assert r["status"] == "ready" and r["asked"]["by"] == "Rep"
    assert "their_words" and rep.get("/api/export.csv").text.count("\n") == 1  # Nothing leaves before somebody says yes.
    assert [x["id"] for x in boss.get("/api/team").json()["asked"]] == [rid]
    seen = boss.get(f"/api/runs/{rid}").json()
    assert seen["owner"] == "Rep" and seen["gate"] is False
    assert boss.post(f"/api/runs/{rid}/sendback", json={"text": "Shorter please"}).json()["sent_back"]["why"] == "Shorter please"
    assert not boss.get("/api/team").json()["asked"]
    rep.post(f"/api/runs/{rid}/approve", json={})
    assert boss.post(f"/api/runs/{rid}/approve", json={}).json()["status"] == "approved"
    got = rep.get(f"/api/runs/{rid}").json()
    assert got["status"] == "approved" and got["drafts"]["email"]["approved_by"] == "Manager"
    assert any("Approved" in e["what"] and e["who"] == "Manager" for e in people["admin"].get("/api/team").json()["events"])


def test_an_edit_takes_the_request_back(people):
    rep = people["rep"]
    rid = ready(rep)
    rep.post(f"/api/runs/{rid}/approve", json={})
    text = " ".join(s["text"] for s in rep.get(f"/api/runs/{rid}").json()["drafts"]["email"]["sentences"])
    rep.post(f"/api/runs/{rid}/edit", json={"text": text.replace("?", " now?"), "subject": "hello there"})
    assert not rep.get(f"/api/runs/{rid}").json()["asked"]


def test_without_approvals_a_rep_decides(people):
    assert people["rep"].put("/api/team/settings", json={"value": "off"}).status_code == 403
    people["admin"].put("/api/team/settings", json={"value": "off"})
    rid = ready(people["rep"])
    assert people["rep"].post(f"/api/runs/{rid}/approve", json={}).json()["status"] == "approved"


def test_what_each_role_may_not_do(people):
    rep, boss, admin = people["rep"], people["manager"], people["admin"]
    mine = ready(boss)
    assert rep.get(f"/api/runs/{mine}").status_code == 404
    theirs = ready(rep)
    assert boss.delete(f"/api/runs/{theirs}").status_code == 403
    assert boss.post(f"/api/runs/{theirs}/optout", json={}).status_code == 403
    assert boss.post(f"/api/runs/{theirs}/recheck", json={}).status_code == 403
    off = rep.post("/api/contacts", json={"name": "Jo Park", "company": "Acme", "status": "do_not_contact"}).json()["id"]
    assert [c["name"] for c in admin.get("/api/contacts").json()] == ["Jo Park"]  # One list for everybody.
    for c in (rep, boss):
        assert c.delete(f"/api/contacts/{off}").status_code == 403
        assert c.put("/api/seller", json={"company": "X"}).status_code == 403
        assert c.post("/api/tuning/reset").status_code == 403
        assert c.post("/api/team/invite", json={"role": "admin"}).status_code == 403
        assert c.put("/api/crm/hubspot", json={"value": "pat-" + "a" * 30}).status_code == 403
        assert c.post("/api/crm/file", content=b"a").status_code == 403
        uid = c.get("/api/team").json()["me"]["id"]
        assert c.put(f"/api/team/member/{uid}", json={"role": "admin"}).status_code == 403
    assert not rep.get("/api/team").json()["events"] and not rep.get("/api/team").json()["asked"]
    assert admin.delete(f"/api/contacts/{off}").status_code == 200


def test_teams_cant_see_each_other(people, web):
    other = people["browser"]()
    other.post("/api/team/start", json={"team": "Rivals", "name": "Eve", "email": f"eve{next(n)}@x.com", "password": PW})
    rid = ready(people["rep"])
    uid = people["rep"].get("/api/team").json()["me"]["id"]
    for c in (other, web):
        assert c.get(f"/api/runs/{rid}").status_code == 404
        assert c.post(f"/api/runs/{rid}/approve", json={}).status_code == 404
    assert other.put(f"/api/team/member/{uid}", json={"role": "rep"}).status_code == 404
    assert other.post(f"/api/team/member/{uid}/reset").status_code == 404
    assert other.delete(f"/api/team/member/{uid}").status_code == 404


def test_the_product_is_the_teams_and_the_tone_is_your_own(people):
    sells = {"company": "Brightdesk", "one_line": "Brightdesk sorts mail.", "sender": "Ada", "problems": [{"id": "a", "name": "Too much mail", "signals": ["inbox"], "functions": ["support"]}]}
    assert people["admin"].put("/api/seller", json=sells).status_code == 200
    b = people["rep"].get("/api/boot").json()
    assert b["seller"]["company"] == "Brightdesk" and b["pick"] == "own"
    people["rep"].put("/api/style", json={"style": ["I write short and plain messages to people I know well."]})
    assert people["rep"].get("/api/boot").json()["style"] and not people["manager"].get("/api/boot").json()["style"]
    people["rep"].post("/api/seller/pick", json={"value": "hiring"})
    assert people["manager"].get("/api/boot").json()["pick"] == "own" and people["rep"].get("/api/boot").json()["seller"]["company"] == "Brightdesk"


# Signing in ---------------------------------------------------------------------------------

def test_work_from_before_comes_along_and_stays_private(web):
    rid = ready(web)
    web.post("/api/contacts", json={"company": "Zeta", "status": "customer"})
    web.post("/api/team/start", json={"team": "T", "name": "Ann", "email": f"ann{next(n)}@x.com", "password": PW})
    assert web.get(f"/api/runs/{rid}").status_code == 200 and len(web.get("/api/contacts").json()) == 1
    web.post("/api/team/signout")
    assert web.get(f"/api/runs/{rid}").status_code == 404 and web.get("/api/contacts").json() == []


def test_signing_in_and_what_it_gives_away(people):
    c, i = people["browser"](), next(n)
    people["browser"]().post("/api/team/start", json={"team": "T", "name": "Bo", "email": f"bo{i}@x.com", "password": PW})
    wrong = c.post("/api/team/signin", json={"email": f"bo{i}@x.com", "password": "not the one 1"})
    nobody = c.post("/api/team/signin", json={"email": "nobody@x.com", "password": "not the one 1"})
    assert wrong.status_code == nobody.status_code == 401 and wrong.json() == nobody.json()
    good = c.post("/api/team/signin", json={"email": f" BO{i}@x.com ", "password": PW})
    assert good.status_code == 200
    cookie = good.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    kept = str(db.q("SELECT * FROM sessions")) + str(db.q("SELECT * FROM users"))
    assert PW not in kept and c.cookies["sess"] not in kept
    old = c.cookies["sess"]
    c.post("/api/team/signout")
    c.cookies.set("sess", old)
    assert c.get("/api/team").status_code == 401  # Signing out ends it on the server too.


def test_guessing_passwords_is_stopped(people):
    c, mail = people["browser"](), f"cy{next(n)}@x.com"
    people["browser"]().post("/api/team/start", json={"team": "T", "name": "Cy", "email": mail, "password": PW})
    codes = [c.post("/api/team/signin", json={"email": mail, "password": f"guess number {i}"}).status_code for i in range(12)]
    assert codes[:10] == [401] * 10 and codes[10:] == [429, 429]


@pytest.mark.parametrize("word", ["short", "aaaaaaaaaaaa", "password123", "x" * 250])
def test_weak_passwords_are_refused(web, word):
    assert web.post("/api/team/start", json={"team": "T", "name": "D", "email": f"d{next(n)}@x.com", "password": word}).status_code == 422


@pytest.mark.parametrize("desk", ["u:", "t:"])
def test_a_cookie_cant_name_somebodys_desk(people, desk):
    me = people["rep"].get("/api/team").json()["me"]
    rid = ready(people["rep"])
    tid = team.user(me["id"])["team"]
    c = people["browser"]()
    c.cookies.set("desk", desk + (me["id"] if desk == "u:" else tid) + "x" * 10)
    assert c.get(f"/api/runs/{rid}").status_code == 404
    c.cookies.clear()
    c.cookies.set("desk", desk + (me["id"] if desk == "u:" else tid))
    assert c.get(f"/api/runs/{rid}").status_code == 404 and c.get("/api/contacts").json() == []


def test_an_invite_works_once_and_gives_only_its_role(people):
    code = people["admin"].post("/api/team/invite", json={"role": "rep"}).json()["path"].split("/")[-1]
    assert code not in str(db.q("SELECT * FROM invites"))
    a, b = people["browser"](), people["browser"]()
    assert a.get(f"/api/team/invite/{code}").json()["team"] == "Acme Sales"
    assert a.post("/api/team/join", json={"code": code, "name": "F", "email": "bad", "password": PW}).status_code == 422
    assert a.post("/api/team/join", json={"code": code, "name": "F", "email": f"f{next(n)}@x.com", "password": PW, "role": "admin"}).status_code == 200
    assert a.get("/api/team").json()["me"]["role"] == "rep"
    assert b.post("/api/team/join", json={"code": code, "name": "G", "email": f"g{next(n)}@x.com", "password": PW}).status_code == 404


def test_a_new_password_ends_old_sessions(people):
    uid = people["rep"].get("/api/team").json()["me"]["id"]
    code = people["admin"].post(f"/api/team/member/{uid}/reset").json()["path"].split("/")[-1]
    c = people["browser"]()
    assert c.post("/api/team/join", json={"code": code, "password": "another fine word 2"}).status_code == 200
    assert people["rep"].get("/api/team").status_code == 401 and c.get("/api/team").json()["me"]["id"] == uid


def test_there_is_always_an_admin_and_runs_survive(people):
    admin, rep = people["admin"], people["rep"]
    me, them = admin.get("/api/team").json()["me"]["id"], rep.get("/api/team").json()["me"]["id"]
    assert admin.put(f"/api/team/member/{me}", json={"role": "rep"}).status_code == 422 and admin.delete(f"/api/team/member/{me}").status_code == 422
    rid = ready(rep)
    assert admin.delete(f"/api/team/member/{them}").status_code == 200
    assert rep.get("/api/team").status_code == 401 and not admin.get(f"/api/runs/{rid}").json()["owner"]


def test_closing_a_team_needs_the_password_and_leaves_nothing(people):
    admin = people["admin"]
    ready(people["rep"])
    tid = team.user(admin.get("/api/team").json()["me"]["id"])["team"]
    assert admin.post("/api/team/close", json={"password": "wrong"}).status_code == 401
    desks = list(team.desks(tid)) + [f"t:{tid}"]
    assert admin.post("/api/team/close", json={"password": PW}).status_code == 200
    assert not any(db.q("SELECT 1 FROM runs WHERE desk=?", d) or db.q("SELECT 1 FROM contacts WHERE desk=?", d) for d in desks) and not team.members(tid)


# CRM ----------------------------------------------------------------------------------------

CSV = ("First Name,Last Name,Company Name,Lifecycle Stage,Opted Out of Email,Contact Owner\n"
       "Jo,Park,Acme,customer,false,Lena\nMei,Tan,Theta,lead,TRUE,\nSam,Lee,Beta,opportunity,false,Max\nAl,Roy,Gamma,lead,false,\nIda,Falk,Delta,Closed lost,false,\n,,Omega,Customer,,Lena\n").encode()


def test_a_file_from_the_crm_stops_the_right_people(web):
    got = web.post("/api/crm/file", content=CSV, headers={"X-File-Name": "crm.csv", "Content-Type": "application/octet-stream"}).json()
    assert got["read"] == 6 and got["by"] == {"do_not_contact": 1, "customer": 2, "in_talks": 1}
    web.post("/api/contacts", json={"name": "By Hand", "company": "Kappa", "status": "customer"})
    web.post("/api/crm/file", content=CSV, headers={"X-File-Name": "crm.csv", "Content-Type": "application/octet-stream"})
    assert len(web.get("/api/contacts").json()) == 5  # The new file took the place of the old one, and the line added by hand stayed.


def test_a_file_without_the_right_columns_says_so(web):
    r = web.post("/api/crm/file", content=b"Colour,Size\nred,4\n", headers={"X-File-Name": "x.csv", "Content-Type": "application/octet-stream"})
    assert r.status_code == 422 and "columns" in r.json()["detail"]


@pytest.fixture
def hubspot(monkeypatch):
    """A made-up HubSpot, in the shape of its documentation."""
    monkeypatch.setattr(config, "SECRET", "a secret for tests")
    w = {"people": [], "companies": [], "asked": [], "code": 200}

    def answer(req):
        import json
        assert str(req.url).startswith("https://api.hubapi.com/") and req.headers["authorization"] == "Bearer pat-" + "k" * 30
        body = json.loads(req.content) if req.content else None
        w["asked"].append((req.method, req.url.path, body))
        if w["code"] != 200:
            return httpx.Response(w["code"], json={})
        if req.url.path.endswith("contacts/search"):
            return httpx.Response(200, json={"results": w["people"]})
        if req.url.path.endswith("companies/search"):
            return httpx.Response(200, json={"results": w["companies"]})
        return httpx.Response(201, json={"id": "77"})
    real = httpx.AsyncClient
    monkeypatch.setattr(crm.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer), **kw))
    return w


def connect(c):
    return c.put("/api/crm/hubspot", json={"value": "pat-" + "k" * 30})


def test_hubspot_stops_a_message_to_a_customer(people, hubspot, world):
    set_up(world)
    assert connect(people["admin"]).json()["hubspot"]
    assert "k" * 30 not in str(db.q("SELECT * FROM teams")) + str(people["admin"].get("/api/crm").json()) + str(people["admin"].get("/api/team").json())
    hubspot["people"] = [{"id": "1", "properties": {"firstname": "Jo", "lastname": "Park", "company": "Acme", "lifecyclestage": "customer"}}]
    r = start(people["rep"])
    assert r["status"] == "question" and "customer" in r["headline"]


def test_no_answer_from_hubspot_means_not_going_on(people, hubspot, world):
    set_up(world)
    connect(people["admin"])
    hubspot["code"] = 500
    r = start(people["rep"])
    assert r["status"] == "failed" and "HubSpot" in r["headline"] and not world["asked"]
    hubspot["code"] = 200
    people["rep"].post(f"/api/runs/{r['id']}/retry", json={})
    assert settle(people["rep"], r["id"])["status"] == "ready"


def test_a_visitor_never_reaches_a_crm(web, hubspot, world):
    set_up(world)
    assert web.put("/api/crm/hubspot", json={"value": "pat-" + "k" * 30}).status_code == 401
    assert start(web)["status"] == "ready" and not hubspot["asked"]


def test_only_an_approved_message_is_saved(people, hubspot, world):
    set_up(world)
    connect(people["admin"])
    rid = start(people["admin"])["id"]
    assert people["admin"].post(f"/api/runs/{rid}/crm", json={}).status_code == 422
    people["admin"].post(f"/api/runs/{rid}/approve", json={})
    assert people["admin"].post(f"/api/runs/{rid}/crm", json={}).status_code == 200
    method, path, body = hubspot["asked"][-1]
    assert path.endswith("/notes") and body["associations"][0]["to"]["id"] == "77" and "Not sent by the app" in body["properties"]["hs_note_body"]


@pytest.mark.parametrize("fields,means", [({"hs_email_optout": "true", "lifecyclestage": "customer"}, "do_not_contact"), ({"lifecyclestage": "customer"}, "customer"), ({"num_associated_deals": "2"}, "in_talks"), ({"num_associated_deals": "0"}, None),
                                          ({"lifecyclestage": "lead"}, None), ({"notes_last_contacted": "2020-01-01T00:00:00Z"}, None), ({"hs_lead_status": "IN_PROGRESS"}, "in_talks")])
def test_what_hubspots_fields_mean(fields, means):
    assert crm.meaning(fields) == means


# Learning from replies ----------------------------------------------------------------------

def sent(k, hit, **x):
    return [{"closeness": "own_words", "fit": "names_it", "relevance": "direct", "freshness": "30", **x, "answered": i < hit} for i in range(k)]


def test_a_few_lucky_answers_change_nothing():
    got = learn.suggest(sent(9, 9), DEFAULT_WEIGHTS)
    assert not got["ready"] and "9 of 30" in got["say"]


def test_points_follow_replies_and_the_total_stays():
    got = learn.suggest(sent(25, 10) + sent(25, 1, closeness="their_team", fit="makes_it_likely"), DEFAULT_WEIGHTS)
    w, old = got["weights"], DEFAULT_WEIGHTS
    assert got["ready"] and w["fit"]["makes_it_likely"] / w["fit"]["names_it"] < old["fit"]["makes_it_likely"] / old["fit"]["names_it"]
    assert w["closeness"]["own_words"] - w["closeness"]["their_team"] > old["closeness"]["own_words"] - old["closeness"]["their_team"]
    top = lambda w: sum(max(w[g].values()) for g in ("fit", "closeness", "relevance", "freshness"))
    assert abs(top(w) - top(old)) <= 2 and w["enough"] == old["enough"]
    assert list(w["freshness"].values()) == sorted(w["freshness"].values(), reverse=True)


def test_no_answers_at_all_teaches_nothing():
    assert not learn.suggest(sent(40, 0), DEFAULT_WEIGHTS)["ready"]


def test_points_are_used_only_after_somebody_agrees(web, world, monkeypatch):
    set_up(world)
    assert web.post("/api/tuning/apply").status_code == 422
    assert web.get("/api/tuning?example=1").json()["ready"] and web.get("/api/tuning").json()["sent"] == 0  # The example can't be applied.
    monkeypatch.setattr(learn, "rows", lambda runs: sent(25, 10) + sent(25, 1, closeness="their_team"))
    assert web.post("/api/tuning/apply").status_code == 200
    r = start(web)
    kept = db.get_run(web.cookies["desk"], r["id"])["seller"]["weights"]
    assert kept != DEFAULT_WEIGHTS and web.get("/api/tuning").json()["tuned"]
    web.post("/api/tuning/reset")
    assert not web.get("/api/tuning").json()["tuned"]


def test_a_real_reply_is_counted_and_an_example_isnt(web, world):
    set_up(world)
    rid = start(web)["id"]
    web.post(f"/api/runs/{rid}/approve", json={})
    web.post(f"/api/runs/{rid}/reply", json={"value": "yes"})
    assert learn.rows([{**db.get_run(web.cookies["desk"], rid), "mode": "saved"}]) == []
    got = web.get("/api/tuning").json()
    assert got["sent"] == got["answered"] == 1


# Lists on the server ------------------------------------------------------------------------

@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(config, "HELD", True)
    monkeypatch.setattr(config, "PUBLIC_URL", "https://app.example")
    monkeypatch.setattr(config, "SECRET", "a secret for tests")
    kicks = []

    async def kick():
        kicks.append(1)
        return True
    monkeypatch.setattr(later, "kick", kick)
    db.q("DELETE FROM claims")
    db.q("UPDATE runs SET status='failed' WHERE status IN ('queued','working')")
    return kicks


def test_a_list_finishes_without_a_browser(web, server):
    rows = [{"line": i, "name": c["prospect"]["name"], "role": c["prospect"]["role"], "company": c["prospect"]["company"], "case": "x"} for i, c in enumerate([x for x in web.get("/api/boot").json()["cases"]][:4], 1)]
    bid = web.post("/api/bulk", json={"rows": rows}).json()["id"]
    assert server and {r["status"] for r in web.get(f"/api/bulk/{bid}").json()["runs"]} == {"queued"}
    assert web.post("/api/tick").status_code == 404 and web.post("/api/tick", headers={"X-Tick": "0" * 64}).status_code == 404
    done = web.post("/api/tick", headers={"X-Tick": later.key()}).json()["done"]
    assert done == len(web.get(f"/api/bulk/{bid}").json()["runs"]) and not {r["status"] for r in web.get(f"/api/bulk/{bid}").json()["runs"]} & {"queued", "working"}


def test_when_time_is_up_the_next_worker_takes_over(web, server, monkeypatch):
    rows = [{"line": i, "name": c["prospect"]["name"], "company": c["prospect"]["company"], "role": c["prospect"]["role"], "case": "x"} for i, c in enumerate(web.get("/api/boot").json()["cases"][:5], 1)]
    bid = web.post("/api/bulk", json={"rows": rows}).json()["id"]
    monkeypatch.setattr(config, "BULK_AT_ONCE", 1)
    monkeypatch.setattr(later, "START_UNTIL", 0.05)
    before, rounds = len(server), 0
    while db.waiting_behind(1) and rounds < 30:
        asyncio.run(later.work())
        rounds += 1
    assert 1 < rounds < 30 and len(server) > before
    assert not {r["status"] for r in web.get(f"/api/bulk/{bid}").json()["runs"]} & {"queued", "working"}


def test_two_workers_never_run_at_once_and_a_broken_one_gives_up(web, server, monkeypatch):
    assert db.claim("tick", 35) and asyncio.run(later.work()) == 0
    db.q("DELETE FROM claims")
    c = web.get("/api/boot").json()["cases"][0]["prospect"]
    bid = web.post("/api/bulk", json={"rows": [{"line": 1, "name": c["name"], "company": c["company"], "role": c["role"], "case": "x"}]}).json()["id"]

    async def nothing(desk, rid):
        return False
    monkeypatch.setattr(engine, "hold", nothing)
    asyncio.run(later.work())
    assert web.get(f"/api/bulk/{bid}").json()["runs"][0]["status"] == "failed"


def test_a_paid_plan_is_one_setting():
    import subprocess, sys
    out = subprocess.run([sys.executable, "-c", "from app import config as c; print(c.DAILY_LIVE_RUNS, c.DESK_LIVE_RUNS, c.IP_LIVE_RUNS, c.BULK_AT_ONCE)"], capture_output=True, text=True, cwd=config.ROOT, env={"SEARCH_PLAN": "paid", "PATH": "/usr/bin"})
    assert out.stdout.split() == ["400", "200", "200", "6"], out.stderr


# Somebody nearer to the problem -------------------------------------------------------------

def lead(name, role, company="Acme"):
    return {"url": f"https://www.linkedin.com/in/{name.lower().replace(' ', '-')}", "title": f"{name} - {role} at {company} | LinkedIn", "text": f"{role} at {company}"}


def test_a_chief_executive_comes_with_somebody_nearer(web, world):
    set_up(world)
    world["pages"]["acme.com/team"] = world["pages"]["acme.com/team"].replace("Chief Marketing Officer", "Chief Executive Officer")
    world["ai"]["IdentityRead"] = [{"claims": [{**world["ai"]["IdentityRead"][0]["claims"][0], "role": "Chief Executive Officer"}]}]
    r = start(web, role="CEO")
    assert r["closer"]["boss"] and not any(p["name"] == "Jo Park" for p in r["closer"]["people"])
    world["found"]["head of"] = [lead("Lia Berg", "Head of Customer Support"), lead("Tom Ray", "Head of Customer Support", "Beta"), lead("Max Poe", "CEO"), lead("Ann Lee", "Software Engineer")]
    assert web.post(f"/api/runs/{r['id']}/closer", json={}).status_code == 200
    found = web.get(f"/api/runs/{r['id']}").json()["closer"]
    assert "Lia Berg" in [p["name"] for p in found["people"]] and not {"Tom Ray", "Max Poe", "Jo Park"} & {p["name"] for p in found["people"]}
    at = [p["name"] for p in found["people"]].index("Lia Berg")
    made = web.post(f"/api/runs/{r['id']}/switch", json={"option": str(at)}).json()["id"]
    assert settle(web, made)["prospect"]["name"] == "Lia Berg"
    assert web.post(f"/api/runs/{r['id']}/switch", json={"option": "99"}).status_code == 422


def test_a_good_reason_to_write_needs_nobody_else(web, world):
    set_up(world)
    assert not start(web).get("closer")

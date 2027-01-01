"""What a stranger might try. Each of these got through once, or would be costly if it did."""
import asyncio
import json
import time

import httpcore
import pytest
from fastapi.testclient import TestClient

from app import config, db, engine, guard
from app.main import app
from app.sources import net
from tests.test_live import P, set_up, start

H = {"X-Groundwork": "1"}


@pytest.fixture(autouse=True)
def clean():
    db.q("DELETE FROM uses")
    guard._recent.clear()
    yield
    db.q("DELETE FROM uses")
    guard._recent.clear()


@pytest.mark.parametrize("evil", ["' OR '1'='1", "'; DROP TABLE runs;--", "%", "_" * 12, "' UNION SELECT desk, data FROM runs--", "\x00"])
def test_sql_stays_text(web, evil):
    from urllib.parse import quote
    mine = web.post("/api/runs", json={"case": "opted_out"}).json()["id"]
    with TestClient(app, headers=H) as other:
        for path in ("/api/runs/", "/api/bulk/"):
            assert other.get(path + quote(evil, safe="")).status_code == 404
        other.post("/api/contacts", json={"name": evil + " Ab", "company": evil, "status": "customer"})
        other.delete("/api/contacts/" + quote(evil, safe=""))
        assert TestClient(app, headers=H, cookies={"desk": quote(evil)}).get("/api/runs").json() == []
    assert web.get(f"/api/runs/{mine}").status_code == 200


def test_every_statement_keeps_values_apart_from_sql():
    """No statement is put together from what a visitor sent. The one that names a table takes it from a fixed list."""
    import re
    src = (config.ROOT / "app" / "db.py").read_text()
    assert re.findall(r'q\(f"([^"]+)"', src) == ["DELETE FROM {t} WHERE desk=?"] and 'for t in ("runs", "contacts", "sellers")' in src
    for f in (config.ROOT / "app").rglob("*.py"):
        if f.name != "db.py":
            assert not re.search(r"\.execute\(|db\.q\(f", f.read_text()), f


def test_strangers_see_and_change_nothing(web):
    r = web.post("/api/runs", json={"case": "their_words"}).json()["id"]
    with TestClient(app, headers=H) as other:
        for m, p in (("GET", ""), ("DELETE", ""), ("POST", "/approve"), ("POST", "/work"), ("POST", "/look"), ("POST", "/plain")):
            assert other.request(m, f"/api/runs/{r}{p}", json={} if m == "POST" else None).status_code == 404
    assert web.get(f"/api/runs/{r}").status_code == 200


def test_a_huge_or_bottomless_request_is_turned_away(web):
    def chunks():
        for _ in range(8):
            yield b"A" * 1_000_000
    assert web.post("/api/bulk/file", content=chunks()).status_code == 413
    assert web.post("/api/contacts", content=b"{}", headers={"content-length": "99999999"}).status_code == 413
    deep = '{"a":' * 50000 + "1" + "}" * 50000
    for m, p in (("PUT", "/api/seller"), ("POST", "/api/contacts"), ("POST", "/api/runs")):
        assert web.request(m, p, content=deep, headers={"content-type": "application/json"}).status_code == 422
    assert web.post("/api/bulk/check", json={"text": "Jo Park, CMO, Acme " + "[" * 500}).status_code == 200  # Brackets inside words are fine.


def test_a_new_cookie_doesnt_give_new_searches(world, monkeypatch):
    set_up(world)
    monkeypatch.setattr(config, "IP_LIVE_RUNS", 2)
    codes = []
    for _ in range(4):
        with TestClient(app, headers=H) as fresh:
            codes.append(fresh.post("/api/runs", json={"prospect": P}).status_code)
    assert codes == [200, 200, 429, 429]


def test_deleting_a_run_doesnt_give_its_search_back(web, world):
    set_up(world)
    r = start(web)
    desk = web.cookies["desk"]
    assert db.live_today(desk) == 1
    web.delete(f"/api/runs/{r['id']}")
    assert db.live_today(desk) == 1


def test_ai_buttons_have_a_limit(web, world, monkeypatch):
    monkeypatch.setattr(config, "AI_PER_HOUR", 9)
    got = [web.post("/api/runs", json={"case": "opted_out"}).status_code for _ in range(4)]
    assert got == [200, 200, 429, 429]


def test_a_flood_is_slowed_down(web):
    codes = {web.get("/api/open").status_code for _ in range(950)}
    assert codes == {200, 429}


def test_the_address_header_counts_only_behind_vercel(monkeypatch):
    class R:
        headers = {"x-real-ip": "1.2.3.4"}
        client = type("C", (), {"host": "9.9.9.9"})
    plain = guard.who(R)
    monkeypatch.setattr(config, "ON_VERCEL", True)
    assert guard.who(R) != plain and "1.2.3.4" not in guard.who(R)


@pytest.mark.parametrize("ip,ok", [("8.8.8.8", True), ("127.0.0.1", False), ("10.0.0.5", False), ("169.254.169.254", False), ("::1", False), ("::ffff:127.0.0.1", False), ("64:ff9b::7f00:1", False), ("2002:7f00:1::", False), ("100.64.0.1", False), ("0.0.0.0", False), ("fd00::1", False), ("224.0.0.1", False), ("2606:4700::1111", True)])
def test_only_public_addresses(ip, ok):
    assert net._open(ip) is ok


def test_a_name_that_changes_its_mind_still_cant_reach_inside(monkeypatch):
    """First answer public, second answer private. The connection itself checks again."""
    async def go():
        loop = asyncio.get_running_loop()
        monkeypatch.setattr(loop, "getaddrinfo", lambda *a, **k: answer())

        async def answer():
            return [(2, 1, 6, "", ("127.0.0.1", 80))]
        with pytest.raises(net.Refused):
            await net._Checked().connect_tcp("evil.example", 80)
    asyncio.run(go())


def test_forget_everything(web):
    web.post("/api/runs", json={"case": "opted_out"})
    web.post("/api/contacts", json={"name": "Ann Lee", "company": "Acme", "status": "customer"})
    with TestClient(app, headers=H) as other:
        other.post("/api/contacts", json={"name": "Bo Ray", "company": "Zed", "status": "customer"})
        web.delete("/api/desk")
        assert len(other.get("/api/contacts").json()) == 1
    assert web.get("/api/runs").json() == [] and web.get("/api/contacts").json() == []


def test_headers(web):
    h = web.get("/").headers
    assert h["x-frame-options"] == "DENY" and "object-src 'none'" in h["content-security-policy"] and "unsafe" not in h["content-security-policy"] and "camera=()" in h["permissions-policy"]


def test_formulas_cant_hide_in_a_download(web):
    for n in ("=cmd|' /C calc'!A0 x", "+1+1 x", "-2 x", "@SUM(1) x", "\t=1 x"):
        r = web.post("/api/bulk/check", json={"text": ""})
    from app.main import sheet
    body = sheet("x.csv", ["a"], [["=cmd|' /C calc'!A0"], ["+1"], ["-1"], ["@x"], ["\t=1"], ["ok"]]).body.decode("utf-8-sig")
    assert all(line[:1] in ("'", '"') and line.lstrip('"')[:1] == "'" for line in body.splitlines()[1:6]), body


def _zip(parts):
    import io
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as f:
        for k, v in parts.items():
            f.writestr(k, v)
    return b.getvalue()


def test_files_that_unpack_to_gigabytes_are_refused():
    import io
    import zlib

    import openpyxl

    from app import files
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    with pytest.raises(files.CantRead, match="too big"):
        files.open_file(_zip({"word/document.xml": f"<w:document {w}><w:body>" + "<w:p><w:r><w:t>A</w:t></w:r></w:p>" * 600000 + "</w:body></w:document>"}))
    entity = '<!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/passwd">]>'
    for text in (f'<?xml version="1.0"?><!--{"x" * 3000}-->{entity}<w:document {w}/>', f'<?xml version="1.0" encoding="utf-16"?>{entity}<w:document {w}/>'.encode("utf-16")):
        with pytest.raises(files.CantRead, match="unsafe"):
            files.open_file(_zip({"word/document.xml": text}))
    book = openpyxl.Workbook()
    book.active["A1"], book.active["XFD1048576"] = "Jo Park", "x"
    b = io.BytesIO()
    book.save(b)
    began = time.time()
    files.open_file(b.getvalue())
    assert time.time() - began < 15
    s = zlib.compress(b"BT /F1 9 Tf (A) Tj ET " * 900000, 9)
    with pytest.raises(files.CantRead, match="too big"):
        files.small_enough(b"%PDF-1.4\n4 0 obj<</Length " + str(len(s)).encode() + b"/Filter/FlateDecode>>stream\n" + s + b"\nendstream endobj")


def test_thousands_of_empty_lines_in_a_post_take_no_time():
    from app.sources import linkedin
    began = time.time()
    linkedin.read_post({"url": "https://linkedin.com/posts/jo-park_x-activity-7412345678901234567-a", "title": "x", "text": "\n" * 24000, "date": None}, "Jo Park", "Acme", "", None)
    assert time.time() - began < 1

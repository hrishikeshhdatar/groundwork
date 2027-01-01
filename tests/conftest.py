"""Tests use a small made-up internet and a scripted AI. They need no keys and cost nothing."""
import json
import os
import tempfile
from datetime import date, timedelta

os.environ.update(EXAMPLE_PACE="0", DAILY_LIVE_RUNS="900", DESK_LIVE_RUNS="50", IP_LIVE_RUNS="99999", AI_PER_HOUR="99999", RUNS_PER_HOUR="99999")
os.environ["SQLITE_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
for k in ("GEMINI_API_KEY", "TAVILY_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "DATABASE_URL", "POSTGRES_URL"):
    os.environ[k] = ""

import pytest
from fastapi.testclient import TestClient

from app import config, engine, llm
from app.main import app
from app.sources import apis, net

H = {"X-Groundwork": "1"}


def ago(n):
    return (date.today() - timedelta(days=n)).isoformat()


@pytest.fixture
def web():
    with TestClient(app, headers=H) as c:
        yield c


@pytest.fixture
def world(monkeypatch):
    """pages: address to HTML. feeds: part of an address to JSON. found: part of a search to results. ai: name of the answer's shape to answers."""
    w = {"pages": {}, "feeds": {}, "found": {}, "ai": {"LinkRead": [{"links": []}]}, "asked": [], "prompts": [], "opened": []}

    async def page(url):
        w["opened"].append(url)
        for k, v in w["pages"].items():
            if url.rstrip("/").split("//")[-1].removeprefix("www.") == k:
                return v, url
        for r in [r for rs in w["found"].values() for r in rs]:
            if r["url"] == url and not w.get("blocked"):  # A result of the search can be opened, and says its own date.
                return f"<html><head><meta property='article:published_time' content='{r.get('day') or ''}'><title>{r['title']}</title></head><body><p>{r['text']}</p></body></html>", url
        raise net.Refused("The page isn't there (error 404)")

    async def data(url, headers=None):
        return next((v for k, v in w["feeds"].items() if k in url), None)

    async def search(query, **kw):
        w["asked"].append(query)
        return [apis.doc("article", via_search=True, date_from="search engine", **r) for k, rs in w["found"].items() if k in query for r in rs]

    async def answer(system, prompt, model):
        w["prompts"].append((system, prompt))
        for shape, replies in w["ai"].items():
            if f'"title": "{shape}"' in system:
                reply = replies.pop(0) if len(replies) > 1 else replies[0]
                if isinstance(reply, Exception):
                    raise reply
                return reply if isinstance(reply, str) else json.dumps(reply)
        raise AssertionError("The AI was asked for something the test didn't expect")

    async def nap(_):
        return None

    llm._resting.clear()
    monkeypatch.setattr(net, "page", page)
    monkeypatch.setattr(net, "data", data)
    monkeypatch.setattr(apis, "search", search)
    monkeypatch.setattr(llm, "_gemini", answer)
    monkeypatch.setattr(config, "GEMINI_KEY", "test")
    monkeypatch.setattr(config, "HAS_AI", True)
    monkeypatch.setattr(config, "HAS_SEARCH", True)
    return w


def settle(web, rid, most=400):
    import time
    for _ in range(most):
        r = web.get(f"/api/runs/{rid}").json()
        if not r["busy"]:
            return r
        time.sleep(0.03)
    raise AssertionError(f"Still {r['status']} at {r['next']}")


@pytest.fixture(autouse=True)
def rested():
    import asyncio

    from app import engine
    engine._slots = asyncio.Semaphore(3)  # Each test has its own event loop.
    llm._resting.clear()
    yield
    llm._resting.clear()

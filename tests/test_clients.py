"""The AI and search clients, against the request and response formats in their public docs."""
import json

import httpx
import pytest
from pydantic import BaseModel

from app import config, llm
from app.sources import apis, net


class Shape(BaseModel):
    ok: bool


@pytest.fixture
def wire(monkeypatch):
    seen, replies = [], []

    def handler(request):
        seen.append(request)
        return replies.pop(0)

    monkeypatch.setattr(net, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))

    async def nap(_):
        return None
    monkeypatch.setattr(llm.asyncio, "sleep", nap)
    monkeypatch.setattr(config, "HAS_AI", True)
    return seen, replies


def gem(text):
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "thinking", "thought": True}, {"text": text}]}}]})


async def test_gemini(wire, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_KEY", "k1")
    seen, replies = wire
    replies += [gem("not json"), gem('```json\n{"ok": true}\n```')]
    assert (await llm.ask(Shape, "s", "p")).ok
    assert seen[0].headers["x-goog-api-key"] == "k1" and "k1" not in str(seen[0].url)
    assert str(seen[0].url).endswith(f"/v1beta/models/{config.GEMINI_MODEL}:generateContent")
    assert "didn't fit" in json.loads(seen[1].content)["contents"][0]["parts"][0]["text"]


@pytest.mark.parametrize("code,part", [(403, "key was refused"), (404, "isn't available"), (429, "allowance")])
async def test_gemini_trouble_in_plain_words(wire, monkeypatch, code, part):
    monkeypatch.setattr(config, "GEMINI_KEY", "k1")
    wire[1].extend(httpx.Response(code, text="x") for _ in range(12))
    with pytest.raises(llm.AIProblem, match=part):
        await llm.ask(Shape, "s", "p")


async def test_openai_style(wire, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_KEY", "")
    monkeypatch.setattr(config, "OPENAI_KEY", "k2")
    monkeypatch.setattr(config, "OPENAI_MODEL", "m")
    wire[1].append(httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]}))
    assert (await llm.ask(Shape, "s", "p")).ok
    assert wire[0][0].headers["authorization"] == "Bearer k2"


async def test_tavily(wire, monkeypatch):
    monkeypatch.setattr(config, "TAVILY_KEY", "tvly")
    wire[1].append(httpx.Response(200, json={"results": [
        {"title": "A", "url": "https://a.com/1", "content": "short", "raw_content": "the whole page", "published_date": "Tue, 11 Mar 2025 17:00:00 GMT"},
        {"title": "B", "url": "https://www.linkedin.com/in/x", "content": "y"}]}))
    found = await apis.search("Jo Park Acme", days=180)
    assert [(d["text"], d["date"]) for d in found] == [("the whole page", "2025-03-11")]  # LinkedIn is left out.
    sent = json.loads(wire[0][0].content)
    assert sent["time_range"] == "year" and sent["include_published_date"]
    wire[1].append(httpx.Response(432, text="limit"))
    with pytest.raises(RuntimeError, match="used up"):
        await apis.search("again")


async def test_a_slow_model_is_skipped_next_time(monkeypatch):
    import asyncio

    from app.shapes import ColdRead
    llm._resting.clear()
    asked = []

    async def answer(system, prompt, model):
        asked.append(model)
        if model == config.GEMINI_WRITER:
            await asyncio.sleep(5)
        return '{"could_go_to_anyone": false, "reads_as": "homework"}'
    monkeypatch.setattr(llm, "_gemini", answer)
    monkeypatch.setattr(llm, "PATIENCE", 0.05)
    monkeypatch.setattr(config, "GEMINI_KEY", "k")
    monkeypatch.setattr(config, "HAS_AI", True)
    for _ in range(2):
        await llm.ask(ColdRead, "s", "p", write=True)
    assert asked.count(config.GEMINI_WRITER) == 1 and len(asked) == 3
    llm._resting.clear()


def test_a_slow_model_gets_company(monkeypatch):
    """The second model starts alongside, and the first good answer wins."""
    import asyncio

    from pydantic import BaseModel

    from app import llm

    class Answer(BaseModel):
        x: int

    async def model(system, prompt, name):
        await asyncio.sleep({"slow": 5, "quick": 0.02, "broken": 0.01}[name])
        if name == "broken":
            raise ValueError("no")
        return '{"x": 1}' if name == "quick" else '{"x": 2}'

    llm._resting.clear()
    monkeypatch.setattr(llm.config, "HAS_AI", True)
    monkeypatch.setattr(llm, "SLOW", {False: 0.05, True: 0.05})
    for order in (["slow", "quick"], ["broken", "quick"]):
        monkeypatch.setattr(llm, "_choices", lambda write, o=order: [(model, n) for n in o])
        assert asyncio.run(asyncio.wait_for(llm.ask(Answer, "s", "p"), 4)).x == 1
    assert "slow" in llm._resting
    monkeypatch.setattr(llm, "_choices", lambda write: [(model, "slow"), (model, "broken")])
    monkeypatch.setattr(llm, "PATIENCE", 6)
    assert asyncio.run(asyncio.wait_for(llm.ask(Answer, "s", "p"), 8)).x == 2  # A broken helper doesn't spoil the slow answer.
    llm._resting.clear()

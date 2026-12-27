"""The key setup. No real key is used."""
import importlib.util
import stat
from pathlib import Path

import httpx
import pytest

spec = importlib.util.spec_from_file_location("add_keys", Path(__file__).parent.parent / "scripts" / "add_keys.py")
keys = importlib.util.module_from_spec(spec)
spec.loader.exec_module(keys)


@pytest.fixture
def desk(monkeypatch, tmp_path):
    monkeypatch.setattr(keys, "FILE", tmp_path / ".groundwork.env")
    typed = []
    monkeypatch.setattr(keys.getpass, "getpass", lambda _: typed.pop(0))

    def google(url, headers, **kw):
        if headers["x-goog-api-key"] != "good":
            return httpx.Response(400, text="API key not valid")
        return httpx.Response(200 if "gemini-2.5-flash" in url else 404, text="{}")
    monkeypatch.setattr(keys.httpx, "post", google)
    monkeypatch.setattr(keys.time, "sleep", lambda _: None)
    monkeypatch.setattr(keys.httpx, "get", lambda url, headers, **kw: httpx.Response(200 if headers["Authorization"] == "Bearer good" else 401))
    return typed


def test_it_tries_each_key_and_picks_a_model_that_answers(desk, capsys):
    desk += ["bad", "GEMINI_API_KEY=good", "good"]
    keys.main()
    assert keys.read() == {"GEMINI_API_KEY": "good", "GEMINI_MODEL": "gemini-2.5-flash-lite", "GEMINI_WRITER_MODEL": "gemini-2.5-flash", "TAVILY_API_KEY": "good"}
    assert stat.S_IMODE(keys.FILE.stat().st_mode) == 0o600
    out = capsys.readouterr().out
    assert "refused" in out and "good" not in out


def test_skipping_one_keeps_what_was_saved(desk):
    keys.save({"GEMINI_API_KEY": "old", "TAVILY_API_KEY": "old"})
    desk += ["", "good"]
    keys.main()
    assert keys.read() == {"GEMINI_API_KEY": "old", "TAVILY_API_KEY": "good"}


@pytest.mark.parametrize("status,body,code", [
    (401, {"error": {"message": "Request had invalid authentication credentials.", "details": [{"reason": "ACCESS_TOKEN_TYPE_UNSUPPORTED"}]}}, "refused"),
    (400, {"error": {"message": "API key not valid. Please pass a valid API key.", "details": [{"reason": "API_KEY_INVALID"}]}}, "refused"),
    (403, {"error": {"message": "Your API key was reported as leaked. Please use another API key."}}, "leaked"),
    (403, {"error": {"message": "Generative Language API has not been used in project 1", "details": [{"reason": "SERVICE_DISABLED"}]}}, "blocked"),
    (429, {"error": {"message": "Quota exceeded"}}, "full"), (404, {"error": {"message": "not found"}}, "missing"), (500, None, "error")])
def test_it_says_why_a_key_fails(status, body, code):
    r = httpx.Response(status, json=body) if body else httpx.Response(status, text="oops AQ.secret")
    got, words = keys.reason(r, "AQ.secret")
    assert got == code and "secret" not in words and words.startswith(str(status))


def test_an_openrouter_key(desk, monkeypatch):
    models = {"data": [{"id": "a/small-8b:free", "context_length": 128000, "supported_parameters": ["response_format"]}, {"id": "b/big-120b:free", "context_length": 128000, "supported_parameters": ["response_format"]},
                       {"id": "c/paid-400b", "context_length": 128000, "supported_parameters": ["response_format"]}, {"id": "d/short-70b:free", "context_length": 8000, "supported_parameters": ["response_format"]}]}
    monkeypatch.setattr(keys.httpx, "get", lambda url, **kw: httpx.Response(200, json=models if url.endswith("/models") else {}))
    monkeypatch.setattr(keys.httpx, "post", lambda url, **kw: httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]}))
    keys.save({"GEMINI_API_KEY": "broken"})
    desk += ["sk-or-v1-x", ""]
    keys.main()
    v = keys.read()
    assert v["OPENAI_MODEL"] == "b/big-120b:free,a/small-8b:free,openrouter/free" and "GEMINI_API_KEY" not in v


def test_a_paste_with_invisible_marks():
    assert keys.tidy("\x1b[200~AQ.abc_D-9\x1b[201~ \n") == "AQ.abc_D-9" and keys.tidy('GEMINI_API_KEY="AQ.x"') == "AQ.x"


async def test_free_models_stand_in_for_each_other(monkeypatch):
    from app import config, llm
    from app.shapes import ColdRead
    asked = []

    async def answer(system, prompt, model):
        asked.append(model)
        if model == "one":
            raise httpx.HTTPStatusError("x", request=httpx.Request("POST", "http://x"), response=httpx.Response(429, text="busy"))
        return '{"could_go_to_anyone": false, "reads_as": "homework"}'
    monkeypatch.setattr(llm, "_openai", answer)
    monkeypatch.setattr(config, "OPENAI_KEY", "k")
    monkeypatch.setattr(config, "OPENAI_MODEL", "one, two")
    monkeypatch.setattr(config, "HAS_AI", True)
    await llm.ask(ColdRead, "s", "p")
    assert asked == ["one", "two"]

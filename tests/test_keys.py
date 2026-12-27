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

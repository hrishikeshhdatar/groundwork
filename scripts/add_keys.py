"""Asks for your keys, tries each one, and saves them on this computer only.

Run it with:  bash start.sh keys

What you type stays hidden. The keys are saved in your home folder, in .groundwork.env, so a newer copy of the app finds them too.
"""
import getpass
import os
import re
import sys
import time
from pathlib import Path

import httpx

FILE = Path.home() / ".groundwork.env"
GOOGLE = "https://generativelanguage.googleapis.com/v1beta/models"
READERS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite", "gemini-3.5-flash", "gemini-2.5-flash"]
WRITERS = ["gemini-3.5-flash", "gemini-2.5-flash", "gemini-3.8-flash", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite"]


OPENROUTER = "https://openrouter.ai/api/v1"
ASK = 'Answer with this JSON only: {"ok": true}'


def reason(r: httpx.Response, key: str) -> tuple[str, str]:
    """What the service said: a short code for this script, and its own words, with the key taken out."""
    try:
        e = r.json()
        e = (e[0] if isinstance(e, list) else e).get("error", {})
        why = next((d["reason"] for d in e.get("details", []) if isinstance(d, dict) and d.get("reason")), "") if isinstance(e, dict) else ""
        said = str(e.get("message", "")) if isinstance(e, dict) else str(e)
    except (ValueError, AttributeError, IndexError, TypeError):
        why, said = "", r.text
    said = re.sub(r"(?:AQ\.|AIza|sk-|tvly-)[\w.-]+", "(key)", said.replace(key, "(key)"))
    words = " ".join(f"{r.status_code} {why} {said}".split())[:260]
    if r.status_code == 429:
        return "full", words
    if "leaked" in said.lower():
        return "leaked", words
    if r.status_code == 401 or "API_KEY_INVALID" in why or "API key not valid" in said or "API key expired" in said:
        return "refused", words
    if r.status_code == 403:
        return "blocked", words
    return ("missing" if r.status_code == 404 else "error"), words


def works(key: str, model: str) -> tuple[str, str]:
    """One tiny real call. ("", "") if this key can use this model."""
    try:
        r = httpx.post(f"{GOOGLE}/{model}:generateContent", headers={"x-goog-api-key": key}, timeout=40,
                       json={"contents": [{"parts": [{"text": ASK}]}], "generationConfig": {"responseMimeType": "application/json"}})
    except httpx.HTTPError:
        return "offline", ""
    return ("", "") if r.status_code == 200 else reason(r, key)


def pick(key: str, models: list[str]) -> tuple[str, str, str]:
    """The first model on the list that answers. If none does: why, and in whose words."""
    worst = ("", "")
    for m in models:
        code, words = works(key, m)
        if not code:
            return m, "", ""
        if code in ("refused", "leaked", "offline"):
            return "", code, words
        if not worst[0] or worst[0] == "missing":
            worst = (code, words)
    return "", *worst


def free_models(key: str) -> tuple[list[str], str, str]:
    """OpenRouter's free models that can answer in JSON, tried with one tiny call each. Up to three, so one can stand in for another."""
    head = {"Authorization": f"Bearer {key}"}
    try:
        r = httpx.get(f"{OPENROUTER}/key", headers=head, timeout=25)
        if r.status_code != 200:
            return [], *reason(r, key)
        found = httpx.get(f"{OPENROUTER}/models", timeout=25).json().get("data", [])
    except (httpx.HTTPError, ValueError, AttributeError):
        return [], "offline", ""
    fits = [m for m in found if str(m.get("id", "")).endswith(":free") and (m.get("context_length") or 0) >= 60000 and "response_format" in (m.get("supported_parameters") or [])]
    size = lambda m: max([int(x) for x in re.findall(r"(\d+)b\b", m["id"])] or [0])
    good, last = [], ("missing", "")
    for m in [m["id"] for m in sorted(fits, key=size, reverse=True)][:6] + ["openrouter/free"]:
        try:
            r = httpx.post(f"{OPENROUTER}/chat/completions", headers=head, timeout=60, json={"model": m, "messages": [{"role": "user", "content": ASK}], "response_format": {"type": "json_object"}})
        except httpx.HTTPError:
            continue
        if r.status_code == 200 and '"ok"' in r.text.replace("\\", ""):
            good.append(m)
            if len(good) == 3:
                break
        elif r.status_code != 200:
            last = reason(r, key)
    return (good, "", "") if good else ([], *last)


def tavily(key: str) -> str:
    """Empty if the key works. Checking it uses no search credits."""
    try:
        r = httpx.get("https://api.tavily.com/usage", headers={"Authorization": f"Bearer {key}"}, timeout=25)
    except httpx.HTTPError:
        return "offline"
    return "refused" if r.status_code in (401, 403) else ""


def tidy(typed: str) -> str:
    """Forgives quotes, spaces and a pasted NAME=key."""
    typed = re.sub(r"\x1b\[\d*~|[^\x21-\x7e]", "", typed)  # Some terminals add invisible marks around a paste.
    return re.sub(r"^[A-Z_]+=", "", typed).strip("\"'")


def read() -> dict[str, str]:
    if not FILE.exists():
        return {}
    return dict(line.split("=", 1) for line in FILE.read_text().splitlines() if "=" in line and not line.startswith("#"))


def save(values: dict[str, str]) -> None:
    """Only you can read the file."""
    fd = os.open(FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("# Keys for Groundwork. Don't share this file.\n" + "".join(f"{k}={v}\n" for k, v in values.items() if v))
    os.chmod(FILE, 0o600)


SAY = {"refused": "The key was refused. If you copied all of it, make a new one in a new project, or use OpenRouter instead.",
       "leaked": "This key was shared somewhere, so Google has blocked it. Make a new one, and paste it only here.",
       "blocked": "The key is real, but it isn't allowed to do this. The words below say why.",
       "offline": "No answer. Check your internet connection.", "full": "The key is fine, but its free allowance is used up for now. Try again later.",
       "missing": "The key is fine, but no model this app knows is open to it.", "error": "The service had a problem. Try again in a minute."}


def try_ai(key: str) -> tuple[dict[str, str], str, str]:
    """Settings that work with this key, or why there are none."""
    if key.startswith("sk-or-"):
        models, code, words = free_models(key)
        return ({"OPENAI_API_KEY": key, "OPENAI_BASE_URL": OPENROUTER, "OPENAI_MODEL": ",".join(models)} if models else {}), code, words
    reader, code, words = pick(key, READERS)
    if code == "refused":  # A key made a moment ago can take a few seconds to start working.
        time.sleep(6)
        reader, code, words = pick(key, READERS)
    if not reader:
        return {}, code, words
    return {"GEMINI_API_KEY": key, "GEMINI_MODEL": reader, "GEMINI_WRITER_MODEL": pick(key, WRITERS)[0] or reader}, "", ""


def main() -> None:
    values = read()
    print("\nPaste each key and press Enter. Nothing shows while you paste, and that's normal.\nPress Enter on its own to skip one.\n")
    print("1. The AI, which reads and writes. Either of these works, and both have a free tier:\n   Gemini      https://aistudio.google.com/apikey\n   OpenRouter  https://openrouter.ai/settings/keys")
    while key := tidy(getpass.getpass("   AI key: ")):
        print(f"   Got {len(key)} characters, starting with {key[:3]}. Trying it...")
        got, code, words = try_ai(key)
        if got:
            values = {k: v for k, v in values.items() if not k.startswith(("GEMINI_", "OPENAI_"))} | got
            print(f"   It works, with {got.get('GEMINI_WRITER_MODEL') or got['OPENAI_MODEL'].split(',')[0]}.\n")
            break
        print(f"   {SAY[code]}" + (f"\n   They said: {words}" if words else "") + "\n")
    print("2. Tavily, which searches the web. Get a key at https://app.tavily.com")
    while key := tidy(getpass.getpass("   Tavily key: ")):
        why = tavily(key)
        if not why:
            values["TAVILY_API_KEY"] = key
            print("   It works.\n")
            break
        print(f"   {SAY[why]}\n")
    save(values)
    have = [n for n, k in (("the AI key", "GEMINI_API_KEY"), ("the AI key", "OPENAI_API_KEY"), ("the Tavily key", "TAVILY_API_KEY")) if values.get(k)]
    print(f"Saved on this computer only: {' and '.join(have) or 'no keys yet'}.\n")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped. Nothing was changed.")

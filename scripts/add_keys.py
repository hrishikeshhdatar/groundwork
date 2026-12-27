"""Asks for your keys, tries each one, and saves them on this computer only.

Run it with:  bash start.sh keys

What you type stays hidden. The keys are saved in your home folder, in .groundwork.env, so a newer copy of the app finds them too.
"""
import getpass
import os
import re
import sys
from pathlib import Path

import httpx

FILE = Path.home() / ".groundwork.env"
GOOGLE = "https://generativelanguage.googleapis.com/v1beta/models"
READERS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite", "gemini-3.5-flash", "gemini-2.5-flash"]
WRITERS = ["gemini-3.8-flash", "gemini-3.5-flash", "gemini-2.5-flash", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite"]


def works(key: str, model: str) -> tuple[bool, str]:
    """One tiny real call. (True, "") if this key can use this model."""
    try:
        r = httpx.post(f"{GOOGLE}/{model}:generateContent", headers={"x-goog-api-key": key}, timeout=40,
                       json={"contents": [{"parts": [{"text": 'Answer with this JSON only: {"ok": true}'}]}], "generationConfig": {"responseMimeType": "application/json"}})
    except httpx.HTTPError:
        return False, "offline"
    if r.status_code == 200:
        return True, ""
    if r.status_code in (401, 403) or "API key" in r.text or "API_KEY" in r.text:
        return False, "refused"
    return False, "full" if r.status_code == 429 else "missing" if r.status_code == 404 else f"error {r.status_code}"


def pick(key: str, models: list[str]) -> tuple[str, str]:
    """The first model on the list that answers."""
    why = ""
    for m in models:
        ok, why = works(key, m)
        if ok:
            return m, ""
        if why in ("refused", "offline"):
            break
    return "", why


def tavily(key: str) -> str:
    """Empty if the key works. Checking it uses no search credits."""
    try:
        r = httpx.get("https://api.tavily.com/usage", headers={"Authorization": f"Bearer {key}"}, timeout=25)
    except httpx.HTTPError:
        return "offline"
    return "refused" if r.status_code in (401, 403) else ""


def tidy(typed: str) -> str:
    """Forgives quotes, spaces and a pasted NAME=key."""
    return re.sub(r"^\w+\s*=\s*", "", typed.strip()).strip("\"' ")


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


SAY = {"refused": "That key was refused. Check that you copied all of it.", "offline": "No answer. Check your internet connection.",
       "full": "The key is fine, but its free allowance is used up for now. Try again later.", "missing": "The key is fine, but none of the models this app knows is open to it."}


def main() -> None:
    values = read()
    print("\nPaste each key and press Enter. Nothing shows while you paste, and that's normal.\nPress Enter on its own to skip one.\n")
    print("1. Gemini, which reads and writes. Get a key at https://aistudio.google.com/apikey")
    while key := tidy(getpass.getpass("   Gemini key: ")):
        print("   Trying it...")
        reader, why = pick(key, READERS)
        writer = pick(key, WRITERS)[0] if reader else ""
        if reader:
            values.update(GEMINI_API_KEY=key, GEMINI_MODEL=reader, GEMINI_WRITER_MODEL=writer or reader)
            print(f"   It works. Reading with {reader}, writing with {writer or reader}.\n")
            break
        print(f"   {SAY.get(why, f'Google answered with {why}. Try again in a minute.')}\n")
    print("2. Tavily, which searches the web. Get a key at https://app.tavily.com")
    while key := tidy(getpass.getpass("   Tavily key: ")):
        why = tavily(key)
        if not why:
            values["TAVILY_API_KEY"] = key
            print("   It works.\n")
            break
        print(f"   {SAY[why]}\n")
    save(values)
    have = [n for n, k in (("Gemini", "GEMINI_API_KEY"), ("Tavily", "TAVILY_API_KEY")) if values.get(k)]
    print(f"Saved on this computer only: {' and '.join(have) or 'no keys yet'}.\n")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped. Nothing was changed.")

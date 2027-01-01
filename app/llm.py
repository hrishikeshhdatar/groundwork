"""The only file that talks to an AI model. It asks for JSON, checks the shape, and asks once more if it's wrong."""
import asyncio
import json
import re
import time

import httpx
from pydantic import BaseModel, ValidationError

from . import config, meter
from .sources.net import client


class AIProblem(Exception):
    """Something the rep should read, in plain words."""


PATIENCE = 18  # Seconds for one answer. Then another model gets its turn.
SLOW = {False: 6, True: 13}  # Seconds before a second model starts alongside, when reading and when writing.
REST = 180  # Seconds a full or slow model is left alone.
_no_level: set[str] = set()
_resting: dict[str, float] = {}


async def _gemini(system: str, prompt: str, model: str) -> str:
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3},
    }
    if model.startswith("gemini-3") and model not in _no_level:  # These think for a long time unless told not to.
        body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "low"}
    r = await client().post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", json=body,
                            headers={"x-goog-api-key": config.GEMINI_KEY}, timeout=50)
    if r.status_code == 400 and "hinking" in r.text and model not in _no_level:
        _no_level.add(model)
        return await _gemini(system, prompt, model)
    if r.status_code >= 400:
        raise httpx.HTTPStatusError(r.text[:300], request=r.request, response=r)
    u = r.json().get("usageMetadata") or {}
    meter.add("tokens", int(u.get("totalTokenCount") or 0))
    parts = ((r.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


async def _openai(system: str, prompt: str, model: str) -> str:
    r = await client().post(f"{config.OPENAI_BASE.rstrip('/')}/chat/completions", timeout=60, headers={"Authorization": f"Bearer {config.OPENAI_KEY}"},
                            json={"model": model, "temperature": 0.3, "response_format": {"type": "json_object"},
                                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]})
    if r.status_code >= 400:
        raise httpx.HTTPStatusError(r.text[:300], request=r.request, response=r)
    meter.add("tokens", int((r.json().get("usage") or {}).get("total_tokens") or 0))
    return r.json()["choices"][0]["message"]["content"]


def _hint(e: httpx.HTTPStatusError) -> float:
    """How long the service asks us to wait, in seconds. 0 if it doesn't say."""
    m = re.search(r'"retryDelay":\s*"(\d+(?:\.\d+)?)s"', e.response.text or "") or re.match(r"(\d+)$", e.response.headers.get("retry-after", ""))
    return float(m[1]) if m else 0


def _choices(write: bool) -> list[tuple]:
    """Who can answer, best first. If one model is full or down, the next one takes over."""
    out = []
    if config.GEMINI_KEY:
        first, second = (config.GEMINI_WRITER, config.GEMINI_MODEL) if write else (config.GEMINI_MODEL, config.GEMINI_WRITER)
        out += [(_gemini, m) for m in dict.fromkeys([first, second, *config.GEMINI_SPARE] if write else [first, *[m for m in config.GEMINI_SPARE if "lite" in m], second, *config.GEMINI_SPARE])]
    if config.OPENAI_KEY and config.OPENAI_MODEL:
        out += [(_openai, m.strip()) for m in config.OPENAI_MODEL.split(",") if m.strip()]
    awake = [c for c in out if _resting.get(c[1], 0) < time.time()]
    return awake + [c for c in out if c not in awake]  # Resting ones only if nobody else can.


def _json(text: str) -> str:
    """The JSON in an answer, even if the model wrapped it in a code block or a sentence."""
    text = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    a, b = text.find("{"), text.rfind("}")
    return text[a:b + 1] if 0 <= a < b else text


async def _first(choices: list[tuple], at: int, system: str, prompt: str, slow: float) -> tuple[str, str]:
    """One model answers. If it's slow, the next one starts alongside, and the first good answer wins."""
    spare = at + 1 < len(choices)
    start = lambda i: asyncio.create_task(choices[i][0](system, prompt, choices[i][1]))
    tasks = {start(at): choices[at][1]}
    main, error = next(iter(tasks)), None
    try:
        async with asyncio.timeout(PATIENCE if spare else 50):
            await asyncio.wait(tasks, timeout=slow if spare else None)
            if not main.done() and spare:
                tasks[start(at + 1)] = choices[at + 1][1]
            waiting = set(tasks)
            while waiting:
                done, waiting = await asyncio.wait(waiting, return_when=asyncio.FIRST_COMPLETED)
                for t in sorted(done, key=lambda t: t is not main):
                    if t.exception() is None:
                        if t is not main:
                            _resting[choices[at][1]] = time.time() + REST
                            print(f"ai {choices[at][1]} was slow, {tasks[t]} answered first", flush=True)
                        return t.result(), tasks[t]
                    error = main.exception() if main.done() else t.exception()
            raise error
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def ask(shape: type[BaseModel], system: str, prompt: str, *, write: bool = False) -> BaseModel:
    if not config.HAS_AI:
        raise AIProblem("No AI key is set, so nothing can be read or written live. Add GEMINI_API_KEY to the app's settings.")
    system = f"{system}\n\nAnswer only with JSON that fits this schema:\n{json.dumps(shape.model_json_schema())}"
    choices, at, problem, trouble, wait = _choices(write), 0, "", "", 0.0
    for _ in range(len(choices) + 3):
        await asyncio.sleep(wait)
        call, model = choices[at]
        wait, begun, how = 2, time.time(), "ok"
        try:
            text, model = await _first(choices, at, system, prompt + problem, SLOW[write])
            out = shape.model_validate_json(_json(text))
            meter.add("ai")
            return out
        except ValidationError as e:
            first = e.errors()[0]
            problem = f"\n\nYour last answer didn't fit the schema: {first['msg']} at {first['loc']}. Answer again with valid JSON only."
            trouble = "The AI didn't give a usable answer after several tries. Run it again."
            wait = 0
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            how = str(code)
            if code in (404, 429, 500, 503):
                _resting[model] = time.time() + (3600 if code == 404 else REST)
            if code == 403 and at + 1 < len(choices):  # Closed to one model isn't always closed to all.
                trouble = "The AI key was refused. Check it in the app's settings."
                at, wait = at + 1, 0
            elif code in (401, 403) or (code == 400 and "API key" in e.response.text):
                trouble = "The AI key was refused. Check it in the app's settings."
                other = next((i for i in range(at + 1, len(choices)) if choices[i][0] is not call), None)
                if other is None:
                    raise AIProblem(trouble)
                at, wait = other, 0
            elif code == 404:
                trouble = f"The AI model “{model}” isn't available for this key. Set another one in GEMINI_MODEL."
                if at + 1 >= len(choices):
                    raise AIProblem(trouble)
                at, wait = at + 1, 0
            else:
                trouble = "The AI's free allowance is used up for the moment. Try again in a minute." if code == 429 else "The AI service is having trouble. Try again in a minute."
                if at + 1 < len(choices):
                    at, wait = at + 1, 0
                else:
                    at, wait = 0, min(max(_hint(e), 4), 25)
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
            trouble = "The AI service didn't answer. Try again in a minute."
            how, _resting[model] = "no answer", time.time() + REST
            at = (at + 1) % len(choices)
        finally:
            print(f"ai {shape.__name__} {model} {how} {time.time() - begun:.1f}s", flush=True)  # Never the prompt or the key.
    raise AIProblem(trouble)

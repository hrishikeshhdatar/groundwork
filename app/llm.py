"""The only file that talks to an AI model. It asks for JSON, checks the shape, and asks once more if it's wrong."""
import asyncio
import json
import re

import httpx
from pydantic import BaseModel, ValidationError

from . import config
from .sources.net import client


class AIProblem(Exception):
    """Something the rep should read, in plain words."""


async def _gemini(system: str, prompt: str, model: str) -> str:
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3},
    }
    r = await client().post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", json=body,
                            headers={"x-goog-api-key": config.GEMINI_KEY}, timeout=50)
    if r.status_code >= 400:
        raise httpx.HTTPStatusError(r.text[:300], request=r.request, response=r)
    parts = ((r.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


async def _openai(system: str, prompt: str, model: str) -> str:
    r = await client().post(f"{config.OPENAI_BASE.rstrip('/')}/chat/completions", timeout=60, headers={"Authorization": f"Bearer {config.OPENAI_KEY}"},
                            json={"model": model, "temperature": 0.3, "response_format": {"type": "json_object"},
                                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]})
    if r.status_code >= 400:
        raise httpx.HTTPStatusError(r.text[:300], request=r.request, response=r)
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
        out += [(_gemini, m) for m in dict.fromkeys([first, second, *config.GEMINI_SPARE])]
    if config.OPENAI_KEY and config.OPENAI_MODEL:
        out += [(_openai, m.strip()) for m in config.OPENAI_MODEL.split(",") if m.strip()]
    return out


def _json(text: str) -> str:
    """The JSON in an answer, even if the model wrapped it in a code block or a sentence."""
    text = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    a, b = text.find("{"), text.rfind("}")
    return text[a:b + 1] if 0 <= a < b else text


async def ask(shape: type[BaseModel], system: str, prompt: str, *, write: bool = False) -> BaseModel:
    if not config.HAS_AI:
        raise AIProblem("No AI key is set, so nothing can be read or written live. Add GEMINI_API_KEY to the app's settings.")
    system = f"{system}\n\nAnswer only with JSON that fits this schema:\n{json.dumps(shape.model_json_schema())}"
    choices, at, problem, trouble, wait = _choices(write), 0, "", "", 0.0
    for _ in range(len(choices) + 3):
        await asyncio.sleep(wait)
        call, model = choices[at]
        wait = 2
        try:
            async with asyncio.timeout(50):
                text = await call(system, prompt + problem, model)
            return shape.model_validate_json(_json(text))
        except ValidationError as e:
            first = e.errors()[0]
            problem = f"\n\nYour last answer didn't fit the schema: {first['msg']} at {first['loc']}. Answer again with valid JSON only."
            trouble = "The AI didn't give a usable answer after several tries. Run it again."
            wait = 0
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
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
            at = (at + 1) % len(choices)
    raise AIProblem(trouble)

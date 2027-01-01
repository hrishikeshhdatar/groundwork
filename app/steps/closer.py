"""Somebody nearer to the problem. A chief executive rarely reads feedback; the head of support does, every day.

First the company's own team page, which costs nothing. Then, only when asked, what the search engine shows of LinkedIn.
Names found this way are leads. Whoever is chosen goes through every check like anybody else.
"""
import asyncio

from ..rules import names
from ..sources import apis, linkedin
from . import identity

LOOK_FOR = {"people": "head of HR people", "support": "head of customer support", "marketing": "head of marketing", "sales": "head of sales", "product": "head of product", "engineering": "head of engineering",
            "operations": "head of operations", "finance": "finance director controller", "legal": "head of legal", "academics": "academic director dean"}


def wanted(seller: dict) -> list[str]:
    """The departments that have the problems we solve, the most often named first."""
    count: dict[str, int] = {}
    for p in seller["problems"]:
        for f in p["functions"]:
            count[f] = count.get(f, 0) + 1
    return sorted(count, key=lambda f: -count[f])


def top(role: str) -> bool:
    return "whole_company" in names.functions_of(role)


def on_page(people: list[dict], seller: dict, person: str) -> list[dict]:
    near = [p for p in identity.suggest(people, seller, 8) if not names.same_name(p["name"], person) and not top(p["role"]) and set(names.functions_of(p["role"])) & set(wanted(seller))]
    return [{"name": p["name"], "role": p["role"], "url": "", "seen": "On the company's team page"} for p in near[:3]]


async def search(company: str, site: str, seller: dict, person: str = "") -> list[dict]:
    want = wanted(seller)
    asks = [f"{LOOK_FOR.get(f, 'head of ' + names.FUNCTIONS[f][0].lower())} {company} LinkedIn" for f in want[:3]]
    done = await asyncio.gather(*(apis.search(q, domains=["linkedin.com"], n=8) for q in asks), return_exceptions=True)
    if done and all(isinstance(r, Exception) for r in done):
        raise done[0]
    out: list[dict] = []
    for d in [d for r in done if not isinstance(r, Exception) for d in r]:
        shown = d["title"].partition(" - ")[0].partition(" | ")[0].strip()
        if not names.looks_like_name(shown):
            continue
        p = linkedin.read_profile(d, shown, company, site)
        role = p and (p["role"] or p["headline"])
        if not p or not p["here"] or top(role) or names.same_name(shown, person) or any(names.same_name(shown, o["name"]) for o in out):
            continue
        fits = [f for f in want if f in names.functions_of(role)]
        if fits:
            out.append({"name": shown, "role": role[:100], "url": p["url"], "seen": "On LinkedIn, as the search engine shows it", "_": (not names.is_senior(role), want.index(fits[0]))})
    return [{k: v for k, v in p.items() if k != "_"} for p in sorted(out, key=lambda p: p["_"])[:4]]

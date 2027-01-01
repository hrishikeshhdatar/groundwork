"""The structured sources: search, podcasts, job boards, filings and the web archive.
Each returns plain documents, so the process never cares where one came from."""
import asyncio
import re
from datetime import date
from urllib.parse import quote

from .. import config, meter
from ..rules import dates, names
from . import net


def doc(kind, url, title, text, *, publisher="", day=None, date_from="", **more) -> dict:
    return {"kind": kind, "url": url, "title": (title or "")[:240], "text": text or "", "publisher": publisher or names.site_of(url),
            "date": dates.iso(dates.parse(day)), "date_from": date_from if day else "", **more}


# Search -----------------------------------------------------------------------------------

class SearchDown(RuntimeError):
    """Search didn't work. That says nothing about the prospect, so it must never look like “nothing found”."""


async def search(query: str, *, topic="general", days: int | None = None, domains: list[str] | None = None, n=5, deep=False) -> list[dict]:
    if not config.TAVILY_KEY:
        return []
    body = {"query": query[:380], "topic": topic, "search_depth": "advanced" if deep else "basic", "max_results": n, "include_raw_content": "text", "include_published_date": True}
    if days:
        body["time_range"] = "year" if days > 31 else "month"
        body["filter_by_published_date"] = True
    if domains:
        body["include_domains"] = domains
    meter.add("searches")
    meter.add("credits", 2 if deep else 1)  # A deep search costs two.
    try:
        r = await net.client().post("https://api.tavily.com/search", json=body, headers={"Authorization": f"Bearer {config.TAVILY_KEY}"}, timeout=25)
        if r.status_code in (401, 403):
            raise SearchDown("The search key was refused. Check TAVILY_API_KEY.")
        if r.status_code in (429, 432, 433):
            raise SearchDown("The search allowance is used up for now.")
        r.raise_for_status()
        found = r.json().get("results", [])
    except (net.httpx.HTTPError, ValueError, AttributeError):
        raise SearchDown("The search service didn't answer.")
    return [doc("article", x["url"], x.get("title"), x.get("raw_content") or x.get("content"), day=x.get("published_date"), date_from="search engine",
                via_search=True) for x in found if isinstance(x, dict) and x.get("url") and ("linkedin.com" in x["url"]) == bool(domains and "linkedin.com" in domains)]  # LinkedIn has its own reader, in linkedin.py.


async def gather_searches(queries: list[str], *, n=6) -> list[dict]:
    """Several searches at once. One may fail. If all do, search is down."""
    done = await asyncio.gather(*(search(q, n=n) for q in queries), return_exceptions=True)
    down = [r for r in done if isinstance(r, Exception)]
    if down and len(down) == len(done):
        raise down[0]
    return [d for r in done if not isinstance(r, Exception) for d in r]


# Podcasts ---------------------------------------------------------------------------------

async def podcasts(person: str) -> list[dict]:
    found = await net.data(f"https://itunes.apple.com/search?term={quote(person)}&entity=podcastEpisode&limit=20")
    out = []
    for x in (found or {}).get("results", []):
        text = f"{x.get('trackName', '')}\n{x.get('description') or x.get('shortDescription') or ''}"
        if names.names_person(text, person):
            out.append(doc("podcast", x.get("trackViewUrl", ""), x.get("trackName"), re.sub(r"<[^>]+>", " ", text), publisher=x.get("collectionName", "Podcast"),
                           day=x.get("releaseDate"), date_from="podcast listing"))
    return out


# Job boards -------------------------------------------------------------------------------

def _job(title, team, place, day, url, text) -> dict:
    return {"title": (title or "").strip(), "team": team or "", "place": place or "", "date": dates.iso(dates.parse(day)), "url": url or "",
            "text": re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or ""))[:6000]}


async def _greenhouse(token):
    import html
    found = await net.data(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true")
    return [_job(j.get("title"), ", ".join(d["name"] for d in j.get("departments", []) if d.get("name")), (j.get("location") or {}).get("name"),
                 j.get("first_published") or j.get("updated_at"), j.get("absolute_url"), html.unescape(j.get("content") or "")) for j in (found or {}).get("jobs", [])]


async def _lever(token):
    found = await net.data(f"https://api.lever.co/v0/postings/{token}?mode=json")
    return [_job(j.get("text"), (j.get("categories") or {}).get("team") or (j.get("categories") or {}).get("department"), (j.get("categories") or {}).get("location"),
                 j.get("createdAt"), j.get("hostedUrl"), j.get("descriptionPlain")) for j in (found if isinstance(found, list) else [])]


async def _ashby(token):
    found = await net.data(f"https://api.ashbyhq.com/posting-api/job-board/{token}")
    return [_job(j.get("title"), j.get("department") or j.get("team"), j.get("location"), j.get("publishedAt"), j.get("jobUrl"), j.get("descriptionPlain"))
            for j in (found or {}).get("jobs", [])]


BOARDS = {
    "greenhouse": (_greenhouse, r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)"),
    "lever": (_lever, r"jobs\.(?:eu\.)?lever\.co/([\w-]+)"),
    "ashby": (_ashby, r"jobs\.ashbyhq\.com/([\w.%-]+)"),
}


async def jobs(company: str, website: str, code: str = "") -> tuple[str, list[dict]]:
    """The company's own job board. A link on its site is certain. A guess by name has to be checked."""
    for board, (read, rx) in BOARDS.items():
        m = re.search(rx, code or "")
        if m and m.group(1) not in ("embed", "api"):
            found = await read(m.group(1))
            if found:
                return board, found
    stem = names.site_of(website).split(".")[0]
    guesses = list(dict.fromkeys(g for g in (stem, names.company_key(company).replace(" ", "")) if len(g) > 2))[:2]
    tries = [(b, read, g) for g in guesses for b, (read, _) in BOARDS.items()]
    results = await asyncio.gather(*(read(g) for _, read, g in tries))
    for (board, _, _), found in zip(tries, results):
        # Somebody else may own that name on the board, so the ads must name this company.
        if found and sum(names.names_company(f"{j['text']} {j['title']}", company) for j in found[:12]) >= min(2, len(found)):
            return board, found
    return "", []


# US filings -------------------------------------------------------------------------------

_tickers: dict | None = None


async def filings(company: str, person: str, today: date) -> list[dict]:
    """8-K item 5.02 is where a listed company has to report that an officer or director comes or goes."""
    global _tickers
    if not config.CONTACT:
        return []
    head = {"User-Agent": f"Groundwork {config.CONTACT}"}
    if _tickers is None:
        _tickers = await net.data("https://www.sec.gov/files/company_tickers.json", head) or {}
    hit = next((t for t in _tickers.values() if names.same_company(t.get("title", ""), company)), None)
    if not hit:
        return []
    cik = int(hit["cik_str"])
    found = await net.data(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", head)
    recent = ((found or {}).get("filings") or {}).get("recent") or {}
    picks = [i for i, f in enumerate(recent.get("form", [])) if f == "8-K" and "5.02" in recent["items"][i]
             and (dates.age(recent["filingDate"][i], today) or 0) < 560][:4]
    out = []
    from .page import read
    for i in picks:
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{recent['accessionNumber'][i].replace('-', '')}/{recent['primaryDocument'][i]}"
        try:
            status, html, _, _ = await net._get(url, head)
        except (net.httpx.HTTPError, net.Refused):
            continue
        text = read(html, url)["text"] if status == 200 else ""
        if names.names_person(text, person):
            out.append(doc("filing", url, f"{hit['title']} 8-K: change of officers or directors", text, publisher="US SEC filing", day=recent["filingDate"][i], date_from="filing date"))
    return out


# The web archive --------------------------------------------------------------------------

async def last_listed(url: str, person: str) -> dict | None:
    """The latest archived copy of the team page that still showed this person."""
    from .page import read, roster
    found = await net.data(f"https://web.archive.org/cdx/search/cdx?url={quote(url, safe='')}&output=json&filter=statuscode:200&fl=timestamp,original&collapse=timestamp:6&limit=-14")
    for stamp, original in reversed((found or [])[1:]):
        copy = f"https://web.archive.org/web/{stamp}id_/{original}"
        try:
            status, html, _, _ = await net._get(copy)
        except (net.httpx.HTTPError, net.Refused):
            continue
        if status == 200:
            hit = next((p for p in roster(read(html, original)) if names.same_name(p["name"], person)), None)
            if hit:
                return {"date": f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}", "role": hit["role"], "url": copy.replace("id_/", "/")}
    return None

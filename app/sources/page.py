"""Reading a web page the way a visitor sees it.

Many sites keep former leaders in hidden pop-ups or in the page's code. A tool that looks for a
name anywhere in the file will say that person still works there. This one separates what a
visitor can see from what is only in the code.
"""
import json
import re

from bs4 import BeautifulSoup, Comment

from ..rules import dates, names

_HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)
_ROOTS = {"__next", "root", "app", "page", "content", "wrapper", "___gatsby", "__nuxt"}
_BLOCKS = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "td", "th", "tr", "section", "article", "header", "footer",
           "blockquote", "figcaption", "dt", "dd", "br", "button", "a", "span", "strong", "b", "em"}


def _is_hidden(tag) -> bool:
    a = tag.attrs or {}
    aria = str(a.get("aria-hidden", "")).lower() == "true"
    if aria and (a.get("id") in _ROOTS or tag.find(["main", "h1"])):
        aria = False  # The page itself, marked as hidden only because a cookie box is open in front of it.
    return ("hidden" in a or aria or bool(_HIDDEN_STYLE.search(str(a.get("style", ""))))
            or a.get("role") == "dialog" or (tag.name == "dialog" and "open" not in a) or tag.name == "template")


def _published(soup) -> tuple[str | None, str]:
    found = []
    for s in soup.find_all("script", type="application/ld+json"):
        for m in re.finditer(r'"datePublished"\s*:\s*"([^"]+)"', s.string or ""):
            found.append(dates.parse(m.group(1)))
    for attr in ("article:published_time", "og:published_time", "datePublished", "date", "publish-date", "parsely-pub-date"):
        t = soup.find("meta", attrs={"property": attr}) or soup.find("meta", attrs={"name": attr}) or soup.find("meta", attrs={"itemprop": attr})
        if t and t.get("content"):
            found.append(dates.parse(t["content"]))
    for t in soup.find_all("time", datetime=True)[:2]:
        found.append(dates.parse(t["datetime"]))
    found = [d for d in found if d]
    # Pages get re-published. The oldest date never makes something look fresher than it is.
    return (min(found).isoformat(), "page data") if found else (None, "")


def read(html: str, url: str = "") -> dict:
    soup = BeautifulSoup(html or "", "lxml")
    published, date_from = _published(soup)
    og = soup.find("meta", property="og:title")
    title = (og.get("content") if og else None) or (soup.title.get_text(" ", strip=True) if soup.title else "")
    site = soup.find("meta", property="og:site_name")
    whole_code = html or ""
    links = [(a.get_text(" ", strip=True), a["href"]) for a in soup.find_all("a", href=True)]
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for t in soup(["script", "style", "noscript", "svg", "iframe"]):
        t.decompose()
    hidden_bits = []
    for t in [t for t in soup.find_all(True) if t.attrs is not None and _is_hidden(t)]:
        if t.attrs is None or t.parent is None:
            continue
        hidden_bits.append(t.get_text(" ", strip=True))
        t.decompose()
    lines, current = [], []

    def flush():
        line = re.sub(r"\s+", " ", " ".join(current)).strip()
        if line:
            lines.append(line)
        current.clear()

    inline = {"a", "span", "strong", "b", "em"}

    # A stack instead of a function that calls itself, so a page nested thousands deep can't stop a run.
    todo = [iter((soup.body or soup).children)]
    ends = [False]
    while todo:
        child = next(todo[-1], None)
        if child is None:
            todo.pop()
            if ends.pop():
                flush()
        elif isinstance(child, str):
            if child.strip():
                current.append(child.strip())
        elif child.name:
            block = child.name in _BLOCKS and child.name not in inline
            if block:
                flush()
            todo.append(iter(child.children))
            ends.append(block)
    flush()
    text = "\n".join(lines)
    if not published:
        d = dates.find("\n".join(lines[:40]))
        published, date_from = (d.isoformat(), "text on the page") if d else (None, "")
    return {"url": url, "title": title.strip()[:200], "publisher": (site.get("content") if site else "") or names.site_of(url),
            "text": text, "lines": lines, "date": published, "date_from": date_from, "links": links,
            "hidden": " ".join(hidden_bits), "code": whole_code}


def roster(page: dict) -> list[dict]:
    """Name and job pairs a visitor can see, in the order of the page."""
    out, seen, lines = [], set(), page["lines"]

    def add(name, role):
        name = re.sub(r"\s+", " ", name).strip(" ,-–|")
        role = re.sub(r"\s+", " ", role).strip(" ,-–|:")
        k = " ".join(names.name_parts(name))
        if k and k not in seen:
            seen.add(k)
            out.append({"name": name, "role": role})

    for i, line in enumerate(lines):
        if names.looks_like_name(line):
            for nxt in lines[i + 1:i + 3]:
                if names.looks_like_role(nxt) and not names.looks_like_name(nxt):
                    add(line, nxt)
                    break
                if names.looks_like_name(nxt):
                    break
            continue
        m = re.match(r"^(.{4,42}?)\s*(?:,|\||–|-|:)\s+(.{3,110})$", line)
        if m:
            if names.looks_like_name(m[1]) and names.looks_like_role(m[2]):
                add(m[1], m[2])
            elif names.looks_like_role(m[1]) and names.looks_like_name(m[2]):
                add(m[2], m[1])
    # School disclosures and similar tables: "5 PRINCIPAL NAME Mrs A Kumar"
    for line in lines:
        m = re.search(r"\b(principal|vice[- ]principal|registrar|director)(?:'s)? name\b(?: ?& ?qualification)?\s*:?\s*((?:(?:mrs?|ms|dr)\.? )?[A-Z][A-Za-z.]+(?: [A-Z][A-Za-z.]+){1,3})", line, re.I)
        if m and len(names.name_parts(m[2])) >= 2:
            add(m[2].title() if m[2].isupper() else m[2], m[1].title())
    return out


def only_in_code(page: dict, name: str) -> bool:
    """The name is in the file, but a visitor would never see it."""
    return names.names_person(page["code"], name) and not names.names_person(page["text"], name)

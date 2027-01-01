"""One careful way to open a web page. People type addresses into a public app, so this refuses
anything that isn't an ordinary public website, and it respects robots.txt."""
import asyncio
import ipaddress
import os
import socket
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpcore
import httpx

AGENT = "GroundworkBot/1.0 (outreach research; reads public pages only)"
MAX_BYTES = 4_000_000
PROXIED = any(os.environ.get(k) for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"))
_robots: dict[str, RobotFileParser | None] = {}
_client: httpx.AsyncClient | None = None


class Refused(Exception):
    """The page can't be opened. The message is written for the rep."""


def _open(ip: str) -> bool:
    """Is this an address on the public internet? An old-style address hidden inside a new-style one is unpacked first."""
    a = ipaddress.ip_address(ip.split("%")[0])
    if a.version == 6:
        inner = a.ipv4_mapped or a.sixtofour or (ipaddress.ip_address(int(a) & 0xFFFFFFFF) if a in ipaddress.ip_network("64:ff9b::/96") else None)
        if inner:
            return inner.is_global
        if a.teredo:
            return False
    return a.is_global and not a.is_multicast


class _Checked(httpcore.AsyncNetworkBackend):
    """Looks the name up once, checks the answer, and connects to exactly that address. So a name can't point somewhere else between the check and the call."""

    def __init__(self):
        self.real = httpcore.AnyIOBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except (socket.gaierror, UnicodeError) as e:
            raise httpcore.ConnectError(str(e))
        ips = list(dict.fromkeys(i[4][0] for i in infos))
        if not ips or not all(_open(ip) for ip in ips):
            raise Refused("That address isn't on the public web")
        last = None
        for ip in sorted(ips, key=lambda x: ":" in x)[:3]:
            try:
                return await self.real.connect_tcp(ip, port, timeout=timeout, local_address=local_address, socket_options=socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as e:
                last = e
        raise last

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise Refused("That address isn't on the public web")

    async def sleep(self, seconds):
        await asyncio.sleep(seconds)


def client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(timeout=httpx.Timeout(14, connect=7), headers={"User-Agent": AGENT, "Accept-Language": "en"})
        if not PROXIED:
            _client._transport._pool._network_backend = _Checked()
    return _client


async def public(url: str) -> None:
    try:
        u = urlparse(url)
        odd = u.scheme not in ("http", "https") or not u.hostname or u.port not in (None, 80, 443) or u.username
    except ValueError:
        odd = True
    if odd:
        raise Refused("That isn't an ordinary web address")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(u.hostname, None, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise Refused(f"No website answers at {u.hostname}")
    for info in infos:
        if not _open(info[4][0]):
            raise Refused("That address isn't on the public web")


def join(base: str, href: str) -> str:
    """A broken link on a page is skipped. It must not cost us the page."""
    try:
        return urljoin(base, href)
    except ValueError:
        return ""


async def _get(url: str, headers: dict | None = None) -> tuple[int, str, str, dict]:
    """One page, in at most 20 seconds, however slowly the site sends it."""
    try:
        async with asyncio.timeout(20):
            return await _fetch(url, headers)
    except TimeoutError:
        raise Refused("The site was too slow")
    except (httpx.InvalidURL, UnicodeError):
        raise Refused("That isn't an ordinary web address")


async def _fetch(url: str, headers: dict | None = None) -> tuple[int, str, str, dict]:
    for _ in range(6):
        await public(url)
        async with client().stream("GET", url, headers=headers or {}) as r:
            if r.is_redirect and r.headers.get("location"):
                url = join(url, r.headers["location"])
                continue
            stream = r.extensions.get("network_stream")
            peer = stream.get_extra_info("server_addr") if stream and not PROXIED else None
            if peer and not _open(str(peer[0])):
                raise Refused("That address isn't on the public web")  # The name was pointed elsewhere after the first look.
            body = b""
            async for chunk in r.aiter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    break
            return r.status_code, body.decode(r.encoding or "utf-8", "replace"), url, dict(r.headers)
    raise Refused("The page kept redirecting")


async def allowed(url: str) -> bool:
    u = urlparse(url)
    root = f"{u.scheme}://{u.netloc}"
    if root not in _robots:
        rules: RobotFileParser | None = None
        try:
            status, text, _, _ = await _get(root + "/robots.txt")
            if status == 200:
                rules = RobotFileParser()
                rules.parse(text.splitlines())
        except (httpx.HTTPError, Refused):
            rules = None
        if len(_robots) > 500:
            _robots.clear()
        _robots[root] = rules
    rules = _robots[root]
    return rules is None or rules.can_fetch("GroundworkBot", url)


async def page(url: str) -> tuple[str, str]:
    """The page's HTML and its final address."""
    if not await allowed(url):
        raise Refused("The site asks automated readers to stay out of this page")
    try:
        status, text, final, head = await _get(url)
    except httpx.HTTPError:
        raise Refused("The site didn't answer")
    if status in (401, 403, 429):
        raise Refused("The site turned an automated reader away")
    if status >= 400:
        raise Refused(f"The page isn't there (error {status})")
    if "html" not in head.get("content-type", "html"):
        raise Refused("That address isn't a web page")
    return text, final


async def data(url: str, headers: dict | None = None):
    """JSON from a public API. None if there is nothing there."""
    try:
        status, text, _, _ = await _get(url, headers)
        if status != 200:
            return None
        import json
        return json.loads(text)
    except (httpx.HTTPError, Refused, ValueError):
        return None

"""Fetch public web pages without letting a page address reach this computer or the home network.

The host name is resolved once, every address is checked, and the connection goes to the
checked address, so a DNS answer that changes in between cannot redirect us. Redirects
repeat the same check.
"""

import asyncio
import ipaddress
import re
import socket
import zlib
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

from .errors import AppError

MAX_BYTES = 2_000_000
MAX_REDIRECTS = 5
MAX_DEPTH = 60
TIMEOUT = 15
TEXT_TYPES = ("text/", "application/json", "application/xhtml", "application/xml")
AGENT = "Mozilla/5.0 (compatible; TurkerAI/1.0; local assistant)"


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        inner = ip.ipv4_mapped or ip.sixtofour
        if inner:
            return is_public(str(inner))
        if ip in ipaddress.ip_network("64:ff9b::/96"):
            return is_public(str(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)))
    return ip.is_global and not ip.is_multicast


async def resolve_public(host: str, port: int) -> str:
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as error:
        raise AppError("page_unreachable", host=host) from error
    addresses = [info[4][0].split("%")[0] for info in infos]
    if not addresses or not all(is_public(address) for address in addresses):
        raise AppError("page_not_public", host=host)
    return addresses[0]


async def _open(client: httpx.AsyncClient, url: str) -> httpx.Response:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
        raise AppError("bad_url")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as error:
        raise AppError("bad_url") from error
    if port not in (80, 443):
        raise AppError("bad_url")
    address = await resolve_public(parts.hostname, port)
    literal = f"[{address}]" if ":" in address else address
    target = parts._replace(netloc=f"{literal}:{port}", fragment="").geturl()
    request = client.build_request(
        "GET", target, headers={"Host": parts.hostname, "User-Agent": AGENT, "Accept-Encoding": "gzip"},
        extensions={"sni_hostname": parts.hostname.encode("idna").decode()})
    return await client.send(request, stream=True)


async def _limited(response: httpx.Response) -> bytes:
    """At most MAX_BYTES, also after unpacking, so that a small reply cannot fill the memory."""
    raw = bytearray()
    async for part in response.aiter_raw():
        raw += part
        if len(raw) > MAX_BYTES:
            break
    encoding = response.headers.get("content-encoding", "identity").lower()
    if encoding == "identity":
        return bytes(raw[:MAX_BYTES])
    if encoding != "gzip":
        raise AppError("page_not_text")
    try:
        return zlib.decompressobj(31).decompress(bytes(raw), MAX_BYTES)
    except zlib.error as error:
        raise AppError("page_not_text") from error


async def _read(response: httpx.Response) -> str:
    kind = response.headers.get("content-type", "").lower()
    if not kind.startswith(TEXT_TYPES):
        raise AppError("page_not_text")
    body = await _limited(response)
    charset = response.charset_encoding or "utf-8"
    try:
        return body.decode(charset, "replace")
    except LookupError:
        return body.decode("utf-8", "replace")


async def fetch_text(url: str) -> dict:
    """Readable text of a public page: {url, title, text}."""
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, trust_env=False) as client:
        try:
            async with asyncio.timeout(TIMEOUT * 2):
                for _ in range(MAX_REDIRECTS + 1):
                    response = await _open(client, url)
                    try:
                        if response.is_redirect:
                            url = urljoin(url, response.headers["location"])
                            continue
                        if response.status_code >= 400:
                            raise AppError("page_status", status_code=response.status_code)
                        raw = await _read(response)
                        is_html = "html" in response.headers.get("content-type", "")
                    finally:
                        await response.aclose()
                    title, text = await asyncio.to_thread(html_to_text, raw) if is_html else ("", raw)
                    return {"url": url, "title": title, "text": text}
        except (httpx.HTTPError, TimeoutError) as error:
            raise AppError("page_unreachable", host=urlsplit(url).hostname or "") from error
    raise AppError("page_unreachable", host=urlsplit(url).hostname or "")


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "form", "template", "iframe", "aside"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "section", "article", "pre", "table"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title = ""
        self._skipping: list[str] = []   # open tags whose text is left out
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            if len(self._skipping) < MAX_DEPTH:
                self._skipping.append(tag)
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self._skipping:
            while self._skipping.pop() != tag:
                pass
        elif tag == "title":
            self._in_title = False
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skipping:
            self.parts.append(data)


def html_to_text(html: str) -> tuple[str, str]:
    parser = _TextExtractor()
    parser.feed(html)
    text = re.sub(r"[ \t\xa0]+", " ", "".join(parser.parts))
    text = re.sub(r" ?\n ?", "\n", text)
    return " ".join(parser.title.split()), re.sub(r"\n{3,}", "\n\n", text).strip()

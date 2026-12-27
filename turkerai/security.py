"""Only the person at this computer may use the app.

The server listens on 127.0.0.1, but web pages and other programs on the same computer can
reach that address too. Three checks stop them:
- Host must be a loopback name, which defeats DNS rebinding.
- Requests that change something must come from our own page (Origin / Sec-Fetch-Site).
- Everything except the start page and /v1 needs the session cookie, which is only set
  by opening the app with a start link. A link works once and only for a few minutes,
  because other users of the computer can read the command line it is passed on.
"""

import hmac
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

from starlette.requests import cookie_parser
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send

COOKIE = "turkerai_session"
LINK_SECONDS = 600
LOOPBACK = {"127.0.0.1", "localhost", "[::1]"}
POLICY = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; font-src 'self'; "
          "connect-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; "
          "frame-ancestors 'none'")
# Runs code written by a model: opaque origin, no network, no access to the app
PREVIEW_POLICY = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                  "img-src data: blob:; font-src data:; media-src data: blob:; webrtc 'block'; frame-ancestors 'self'")
LOCKED_PAGE = """<!doctype html><meta charset="utf-8"><title>Türker AI</title>
<body style="font:16px system-ui;display:grid;place-items:center;height:90vh;text-align:center">
<div><h1>Türker AI</h1><p>Güvenlik için lütfen uygulamayı kendi simgesinden aç.<br>
For your safety, please open the app from its icon.</p></div>"""


def load_token(path: Path) -> str:
    """Secret of this installation, kept so that a restarted app accepts the open window."""
    if path.exists():
        saved = path.read_text(encoding="ascii").strip()
        if len(saved) >= 32:
            return saved
    token = secrets.token_urlsafe(32)
    path.touch(mode=0o600)
    path.write_text(token, encoding="ascii")
    return token


class Keys:
    """Everything derived from the secret of this installation. The secret itself is never sent."""

    def __init__(self, secret: str):
        self._secret = secret.encode()
        self._used: set[str] = set()
        self.cookie = self._sign("cookie")

    def _sign(self, text: str) -> str:
        return hmac.new(self._secret, text.encode(), "sha256").hexdigest()

    def link_key(self) -> str:
        stamp = f"{int(time.time())}-{secrets.token_hex(8)}"
        return f"{stamp}.{self._sign('link ' + stamp)}"

    def accept_link(self, given: str) -> bool:
        """True once for a link that was made here less than ten minutes ago."""
        stamp, _, signature = given.partition(".")
        if not _same(signature, self._sign("link " + stamp)) or given in self._used:
            return False
        self._used.add(given)
        return 0 <= time.time() - int(stamp.split("-")[0]) + 5 < LINK_SECONDS

    def proof(self, nonce: str) -> str:
        return self._sign("ping " + nonce)

    def is_proof(self, nonce: str, given: str) -> bool:
        return _same(given, self.proof(nonce))


def _same(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode(), right.encode())


def _host_name(host: str) -> str:
    return host.rsplit(":", 1)[0] if not host.endswith("]") else host


class Guard:
    def __init__(self, app: ASGIApp, keys: Keys):
        self._app = app
        self._keys = keys

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            if scope["type"] == "lifespan":
                await self._app(scope, receive, send)
            return
        headers = {key.decode("latin-1"): value.decode("latin-1") for key, value in scope["headers"]}
        refusal = self._refuse(scope, headers)
        if refusal:
            await refusal(scope, receive, send)
            return
        await self._app(scope, receive, self._with_headers(scope["path"], send))

    def _refuse(self, scope: Scope, headers: dict):
        path, host = scope["path"], headers.get("host", "")
        if _host_name(host) not in LOOPBACK:
            return JSONResponse({"code": "forbidden", "params": {}}, 403)
        origin = headers.get("origin")
        if origin and urlsplit(origin).netloc != host:
            return JSONResponse({"code": "forbidden", "params": {}}, 403)
        if path.startswith("/v1/") or path == "/api/ping":
            return None  # /v1 checks its own key
        if path == "/start":
            return self._start(scope, headers)
        if scope["method"] not in ("GET", "HEAD") and headers.get("sec-fetch-site", "same-origin") != "same-origin":
            return JSONResponse({"code": "forbidden", "params": {}}, 403)
        if self._signed_in(headers):
            return None
        if path.startswith("/api/"):
            return JSONResponse({"code": "signed_out", "params": {}}, 401)
        return HTMLResponse(LOCKED_PAGE, 401)

    def _start(self, scope: Scope, headers: dict):
        given = scope["query_string"].decode("latin-1").removeprefix("k=")
        if self._signed_in(headers):
            return RedirectResponse("/", 303)
        if not self._keys.accept_link(given):
            return HTMLResponse(LOCKED_PAGE, 401)
        response = RedirectResponse("/", 303)
        response.set_cookie(COOKIE, self._keys.cookie, max_age=400 * 86400, httponly=True, samesite="strict")
        return response

    def _signed_in(self, headers: dict) -> bool:
        # Not http.cookies: it drops everything when another local program has set an unusual cookie
        return _same(cookie_parser(headers.get("cookie", "")).get(COOKIE, ""), self._keys.cookie)

    @staticmethod
    def _with_headers(path: str, send: Send) -> Send:
        policy = PREVIEW_POLICY if path.startswith("/preview/") else POLICY
        extra = [(b"content-security-policy", policy.encode()), (b"x-content-type-options", b"nosniff"),
                 (b"referrer-policy", b"no-referrer"), (b"cross-origin-resource-policy", b"same-origin")]
        if not path.startswith(("/files/", "/images/")):
            extra.append((b"cache-control", b"no-cache"))

        async def wrapped(message):
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message["headers"], *extra]}
            await send(message)
        return wrapped

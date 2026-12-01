# SPDX-License-Identifier: GPL-3.0-or-later
"""Session checks for the local dashboard.

Binding to 127.0.0.1 keeps other computers out, but not other web sites open in the same
browser: a page can still POST to 127.0.0.1 (CSRF) or reach it through a DNS name that
resolves to 127.0.0.1 (DNS rebinding). Every request must therefore come with the session
cookie, an exact local Host and, when the browser sends them, a same-origin Origin and
Sec-Fetch-Site. The token is printed once in the start-up URL and then kept in an
HttpOnly, SameSite=Strict cookie.
"""
from __future__ import annotations

import hmac
import secrets
from http.cookies import CookieError, SimpleCookie

COOKIE_NAME = "genein_session"
TOKEN_PARAMETER = "t"
JSON_CONTENT_TYPE = "application/json"
SECURITY_HEADERS = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    # Observable Plot writes a <style> element into each chart, hence 'unsafe-inline' for
    # styles only. Scripts are limited to files served by the dashboard itself.
    ("Content-Security-Policy",
     "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
     "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; "
     "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'"),
)


def new_token() -> str:
    return secrets.token_hex(32)


def local_hosts(port: int) -> set[str]:
    return {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}


def request_origin_ok(headers, port: int) -> bool:
    """Host must be the local address; Origin and Sec-Fetch-Site must not name another site."""
    hosts = local_hosts(port)
    if headers.get("Host") not in hosts:
        return False
    origin = headers.get("Origin")
    if origin is not None and origin not in {f"http://{host}" for host in hosts}:
        return False
    return headers.get("Sec-Fetch-Site", "same-origin") in ("same-origin", "none")


def cookie_token(headers) -> str | None:
    try:
        cookie = SimpleCookie(headers.get("Cookie", ""))
    except CookieError:
        return None
    morsel = cookie.get(COOKIE_NAME)
    return morsel.value if morsel is not None else None


def token_matches(supplied: str | None, token: str | None) -> bool:
    return bool(token) and isinstance(supplied, str) and supplied.isascii() and hmac.compare_digest(supplied, token)


def session_cookie(token: str) -> str:
    return f"{COOKIE_NAME}={token}; HttpOnly; SameSite=Strict; Path=/"


def is_json_content_type(value: str | None) -> bool:
    return (value or "").split(";", 1)[0].strip().lower() == JSON_CONTENT_TYPE

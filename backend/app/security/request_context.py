"""Per-request metadata: client IP, user agent summary, device cookie, location."""

from __future__ import annotations

import ipaddress
import re
import uuid
from dataclasses import dataclass

from fastapi import Request

from app.config import get_settings
from app.security.crypto import hash_token, looks_like_token

DEVICE_COOKIE = "sg_device"


@dataclass(frozen=True)
class RequestMeta:
    ip: str
    user_agent: str
    device_label: str
    device_token: str | None
    device_hash: str | None
    location: str | None
    request_id: str


def client_ip(request: Request) -> str:
    settings = get_settings()
    if settings.trust_proxy_headers:
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            candidate = fwd.split(",")[0].strip()
            try:
                return str(ipaddress.ip_address(candidate))
            except ValueError:
                pass
    return request.client.host if request.client else "unknown"


def network_prefix(ip: str) -> str:
    """Coarse network bucket (/24 for IPv4, /48 for IPv6) used as a risk signal only."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    prefix = 24 if addr.version == 4 else 48
    return str(ipaddress.ip_network(f"{ip}/{prefix}", strict=False))


_BROWSERS = [
    ("Edge", re.compile(r"Edg(?:e|A|iOS)?/([\d]+)")),
    ("Opera", re.compile(r"OPR/([\d]+)")),
    ("Firefox", re.compile(r"Firefox/([\d]+)")),
    ("Chrome", re.compile(r"Chrome/([\d]+)")),
    ("Safari", re.compile(r"Version/([\d]+).*Safari")),
]
_OSES = [
    ("Windows", re.compile(r"Windows NT")),
    ("Android", re.compile(r"Android")),
    ("iOS", re.compile(r"iPhone|iPad|iPod")),
    ("macOS", re.compile(r"Mac OS X|Macintosh")),
    ("ChromeOS", re.compile(r"CrOS")),
    ("Linux", re.compile(r"Linux")),
]


def describe_user_agent(ua: str) -> str:
    if not ua:
        return "Unknown device"
    browser = next((f"{n} {m.group(1)}" for n, rx in _BROWSERS if (m := rx.search(ua))), None)
    os_name = next((n for n, rx in _OSES if rx.search(ua)), None)
    if "HeadlessChrome" in ua:
        browser = "Headless Chrome"
    parts = [p for p in (browser, os_name) if p]
    return " on ".join(parts) if parts else "Unknown browser"


def approximate_location(request: Request) -> str | None:
    """Only derived from a trusted edge proxy header; never guessed."""
    if not get_settings().trust_proxy_headers:
        return None
    country = request.headers.get("cf-ipcountry") or request.headers.get("x-geo-country")
    if country and re.fullmatch(r"[A-Z]{2}", country) and country not in ("XX", "T1"):
        return country
    return None


def get_request_meta(request: Request) -> RequestMeta:
    ua = (request.headers.get("user-agent") or "")[:512]
    device_token = request.cookies.get(DEVICE_COOKIE)
    if device_token and not looks_like_token(device_token):
        device_token = None
    return RequestMeta(
        ip=client_ip(request),
        user_agent=ua,
        device_label=describe_user_agent(ua),
        device_token=device_token,
        device_hash=hash_token(device_token, "device") if device_token else None,
        location=approximate_location(request),
        request_id=getattr(request.state, "request_id", None) or str(uuid.uuid4()),
    )

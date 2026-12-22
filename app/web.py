"""Request-wide concerns: origin checks, security headers and template helpers."""

from __future__ import annotations

import hashlib
from datetime import timedelta
from functools import lru_cache
from itertools import groupby
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, current_app, jsonify, request, url_for
from markupsafe import Markup, escape

from app import rules
from app.clock import now

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
CONTENT_SECURITY_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; "
    "frame-ancestors 'none'; manifest-src 'self'"
)


def init_app(app: Flask) -> None:
    app.before_request(reject_cross_site_writes)
    app.after_request(security_headers)
    app.add_template_filter(format_utc, "utc")
    app.add_template_filter(format_iso, "iso")
    app.add_template_filter(when)
    app.add_template_filter(day_heading)
    app.add_template_filter(clock_time)
    app.add_template_filter(plural)
    app.add_template_filter(file_size)
    app.add_template_filter(stamp)
    app.add_template_filter(zip_self)
    app.add_template_filter(groupby_day)
    app.add_template_global(static_url)
    app.add_template_global(rules, "rules")


def reject_cross_site_writes():
    """Another website open in the tester's browser must not be able to write here.

    Browsers label cross-site requests; scripts and the runner send neither header."""
    if request.method in SAFE_METHODS:
        return None
    origin = request.headers.get("Origin")
    site = request.headers.get("Sec-Fetch-Site")
    foreign = origin is not None and urlsplit(origin).netloc != request.host
    if foreign or site in ("cross-site", "same-site"):
        message = "This request came from another site, so nothing was saved."
        if request.path.startswith("/api/"):
            return jsonify(error={"code": "cross-site-request", "message": message}), 403
        return message, 403, {"Content-Type": "text/plain; charset=utf-8"}
    return None


def security_headers(response):
    response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if request.endpoint == "static":
        if "v" not in request.args and not request.path.endswith(".woff2"):
            response.headers["Cache-Control"] = "no-cache"
    else:
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.add("Vary", "HX-Request")
    return response


@lru_cache(maxsize=256)
def _digest(path: str, _mtime: int) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:10]


def static_url(filename: str) -> str:
    """Static address that changes with the file, so it can be cached for a year."""
    path = Path(current_app.static_folder, filename)
    return url_for("static", filename=filename, v=_digest(str(path), path.stat().st_mtime_ns))


# ------------------------------------------------------------------- dates


def format_utc(value) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S UTC") if value else ""


def format_iso(value) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ") if value else ""


def clock_time(value) -> str:
    return value.strftime("%H:%M UTC")


def _relative(value) -> str | None:
    days = (now().date() - value.date()) / timedelta(days=1)
    return {0: "Today", 1: "Yesterday"}.get(days)


def when(value, inline: bool = False) -> str:
    day = _relative(value)
    if day and inline:
        day = day.lower()
    if not day:
        day = f"{value.day} {value:%b}" + ("" if value.year == now().year else f" {value.year}")
    return f"{day} {value:%H:%M} UTC"


def stamp(value, inline: bool = False) -> Markup:
    return Markup('<time datetime="{}" title="{}">{}</time>').format(
        format_iso(value), format_utc(value), escape(when(value, inline))
    )


def day_heading(value) -> str:
    full = f"{value:%A} {value.day} {value:%B}"
    if value.year != now().year:
        full += f" {value.year}"
    day = _relative(value)
    return f"{day}, {full}" if day else full


def plural(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else many or one + 's'}"


def file_size(size: int) -> str:
    value = float(size)
    for unit in ("bytes", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "bytes" else f"{value:.1f} {unit}"
        value /= 1024
    return ""


def zip_self(values) -> list[tuple[str, str]]:
    """(value, label) pairs for choices whose label is the value."""
    return [(v, v) for v in values]


def groupby_day(events) -> list[tuple[str, list]]:
    """Consecutive events of one UTC day, keeping their order."""
    return [(day, list(group)) for day, group in groupby(events, lambda e: e.at.date().isoformat())]

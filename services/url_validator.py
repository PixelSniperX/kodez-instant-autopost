"""URL extraction and validation for photo captions."""
from __future__ import annotations

import ipaddress
import re
import string
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Iterable
from urllib.parse import quote, urlsplit, urlunsplit

if TYPE_CHECKING:  # pragma: no cover
    from aiogram.types import MessageEntity

# Telegram rejects inline button URLs longer than 2048 characters.
MAX_URL_LENGTH = 2048

_URL_RE = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
_HOST_RE = re.compile(
    r"^(?=.{1,253}$)(?:[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?\.)+[a-z0-9-]{2,63}$"
)
_CLOSERS = {")": "(", "]": "[", "}": "{"}
_TRAILING_PUNCTUATION = ".,;:!?»”’›"


@dataclass(slots=True)
class UrlScan:
    """Result of scanning a caption: valid URLs in order of appearance, plus rejected ones."""

    valid: list[str] = field(default_factory=list)
    invalid: list[str] = field(default_factory=list)


def _strip_trailing(url: str) -> str:
    while url:
        last = url[-1]
        if last in _TRAILING_PUNCTUATION:
            url = url[:-1]
        elif last in _CLOSERS and url.count(last) > url.count(_CLOSERS[last]):
            url = url[:-1]
        else:
            break
    return url


def _validate_host(host: str) -> str | None:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if not ip.is_global:
            return None
        return f"[{ip}]" if ip.version == 6 else str(ip)

    try:
        ascii_host = host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None
    if not _HOST_RE.match(ascii_host):
        return None
    if ascii_host.rsplit(".", 1)[1].isdigit():
        return None
    return ascii_host


def normalize_url(raw: str) -> str | None:
    """Return a safe, normalized http(s) URL, or None if ``raw`` is not acceptable."""
    candidate = _strip_trailing(raw.strip())
    if not candidate or len(candidate) > MAX_URL_LENGTH:
        return None
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in candidate):
        return None

    try:
        parts = urlsplit(candidate)
        port = parts.port
    except ValueError:
        return None

    if parts.scheme.lower() not in ("http", "https"):
        return None
    if "@" in parts.netloc:  # credentials in URLs are never accepted
        return None
    if port is not None and not 1 <= port <= 65535:
        return None
    if not parts.hostname:
        return None

    host = _validate_host(parts.hostname)
    if host is None:
        return None
    netloc = host if port is None else f"{host}:{port}"

    safe = string.punctuation
    result = urlunsplit(
        (
            parts.scheme.lower(),
            netloc,
            quote(parts.path, safe=safe),
            quote(parts.query, safe=safe),
            quote(parts.fragment, safe=safe),
        )
    )
    return result if len(result) <= MAX_URL_LENGTH else None


def _utf16_index(text: str, offset: int) -> int:
    """Convert a Telegram (UTF-16) entity offset into a Python string index."""
    return len(text.encode("utf-16-le")[: offset * 2].decode("utf-16-le", errors="ignore"))


def _utf16_slice(text: str, offset: int, length: int) -> str:
    raw = text.encode("utf-16-le")[offset * 2 : (offset + length) * 2]
    return raw.decode("utf-16-le", errors="ignore")


def find_urls(text: str | None, entities: Iterable["MessageEntity"] | None = None) -> UrlScan:
    """Extract http/https URLs from caption text and its entities.

    Text-link entities (hidden hyperlinks) and visible URLs are both considered and
    returned in order of appearance. Duplicates are removed.
    """
    scan = UrlScan()
    if not text:
        return scan

    candidates: list[tuple[int, int, str]] = []  # (position, priority, raw)
    for match in _URL_RE.finditer(text):
        candidates.append((match.start(), 1, match.group()))

    for entity in entities or ():
        etype = getattr(entity, "type", None)
        if etype == "text_link" and getattr(entity, "url", None):
            candidates.append((_utf16_index(text, entity.offset), 0, entity.url))
        elif etype == "url":
            raw = _utf16_slice(text, entity.offset, entity.length)
            if not raw.lower().startswith(("http://", "https://")):
                # Bare domains like "example.com" are reported as invalid on purpose.
                candidates.append((_utf16_index(text, entity.offset), 1, raw))

    seen_valid: set[str] = set()
    seen_invalid: set[str] = set()
    for _, _, raw in sorted(candidates, key=lambda c: (c[0], c[1])):
        normalized = normalize_url(raw)
        if normalized is None:
            if raw not in seen_invalid:
                seen_invalid.add(raw)
                scan.invalid.append(raw)
        elif normalized not in seen_valid:
            seen_valid.add(normalized)
            scan.valid.append(normalized)
    return scan

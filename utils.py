"""Small shared helpers."""
from __future__ import annotations

import html
from datetime import datetime


def esc(value: object) -> str:
    """HTML-escape any value for safe use in Telegram HTML messages."""
    return html.escape(str(value), quote=False)


def human_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    if minutes or hours or days:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


def format_ts(value: str | None) -> str:
    """Format a stored UTC timestamp ('YYYY-MM-DDTHH:MM:SSZ') for display."""
    if not value:
        return "—"
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return value

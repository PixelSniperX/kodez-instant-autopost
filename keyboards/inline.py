"""Inline keyboards."""
from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

VIEW_LABEL = "බලන්න"
DOWNLOAD_LABEL = "Download"


def build_post_keyboard(url: str) -> InlineKeyboardMarkup:
    """Two URL buttons on one row: [ බලන්න ] [ Download ], both opening ``url``."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=VIEW_LABEL, url=url),
                InlineKeyboardButton(text=DOWNLOAD_LABEL, url=url),
            ]
        ]
    )

"""Inline keyboards."""
from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

VIEW_LABEL = "බලන්න"
DOWNLOAD_LABEL = "Download"


def build_post_keyboard(url: str) -> InlineKeyboardMarkup:
    """Two stacked URL buttons (one per row), both opening ``url``:

    [ බලන්න ]
    [ Download ]
    """
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=VIEW_LABEL, url=url)],
            [InlineKeyboardButton(text=DOWNLOAD_LABEL, url=url)],
        ]
    )

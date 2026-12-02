"""Global error handler: log, store, and tell the admin something went wrong."""
from __future__ import annotations

import logging
from typing import Any

from aiogram import Router
from aiogram.types import ErrorEvent

logger = logging.getLogger(__name__)
router = Router(name="errors")


@router.errors()
async def on_error(event: ErrorEvent, **data: Any) -> bool:
    exc = event.exception
    logger.error("Unhandled error while processing an update", exc_info=exc)

    db = data.get("db")
    if db is not None:
        try:
            await db.log_error("handler", f"{type(exc).__name__}: {exc}")
        except Exception:  # noqa: BLE001
            logger.exception("Could not store the error log entry.")

    message = event.update.message
    if message is not None:
        try:
            await message.answer(
                "⚠️ An unexpected error occurred. Nothing was confirmed as published. "
                "Check the channel before retrying, and see the server logs."
            )
        except Exception:  # noqa: BLE001
            logger.debug("Could not send the error notice.", exc_info=True)
    return True

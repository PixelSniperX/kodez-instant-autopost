"""Access control and duplicate-update protection."""
from __future__ import annotations

import logging
import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.enums import ChatType
from aiogram.types import TelegramObject, Update

from database import Database

logger = logging.getLogger(__name__)

_DENIED_COOLDOWN_SECONDS = 60.0


class AccessMiddleware(BaseMiddleware):
    """Registered as an outer middleware on the Update level.

    1. Ignores everything except private-chat messages.
    2. Blocks users that are not listed in the admins table.
    3. Drops Telegram updates that were already processed (e.g. redelivered after a restart).
    """

    def __init__(self, db: Database) -> None:
        self._db = db
        self._denied_at: dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if not isinstance(event, Update):
            return await handler(event, data)

        message = event.message
        user = data.get("event_from_user")
        if message is None or user is None or message.chat.type != ChatType.PRIVATE:
            return None

        if not await self._db.is_admin(user.id):
            logger.warning("Unauthorized access attempt from user_id=%s", user.id)
            await self._notify_denied(message, user.id)
            return None

        if not await self._db.mark_update_processed(event.update_id):
            logger.info("Ignoring duplicate update_id=%s", event.update_id)
            return None

        return await handler(event, data)

    async def _notify_denied(self, message: Any, user_id: int) -> None:
        now = time.monotonic()
        if now - self._denied_at.get(user_id, -_DENIED_COOLDOWN_SECONDS) < _DENIED_COOLDOWN_SECONDS:
            return
        if len(self._denied_at) > 1000:
            self._denied_at.clear()
        self._denied_at[user_id] = now
        try:
            await message.answer("⛔ You are not authorized to use this bot.")
        except Exception:  # noqa: BLE001 - never let a failed notice break processing
            logger.debug("Could not send the unauthorized notice.", exc_info=True)

"""KODEZ Instant AutoPost Button Bot - entry point.

Build. Automate. Scale.
"""
from __future__ import annotations

import asyncio
import logging
import sys
import time

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from config import BOT_NAME, ConfigError, Settings, load_settings
from database import Database
from handlers import admin, errors, photo, start, video
from middlewares import AccessMiddleware
from services.publisher import ChannelError, check_channel_access, parse_channel_identifier

logger = logging.getLogger("kodez")

COMMANDS = [
    BotCommand(command="start", description="Welcome and instructions"),
    BotCommand(command="help", description="Usage instructions"),
    BotCommand(command="status", description="Bot status and channel"),
    BotCommand(command="setchannel", description="Set the destination channel"),
    BotCommand(command="test", description="Test channel access"),
    BotCommand(command="stats", description="Post statistics"),
    BotCommand(command="cancel", description="Cancel the current operation"),
]


class _RedactingFormatter(logging.Formatter):
    """Makes sure the bot token can never appear in log output."""

    def __init__(self, token: str) -> None:
        super().__init__("%(asctime)s %(levelname)-8s %(name)s: %(message)s")
        self._token = token

    def format(self, record: logging.LogRecord) -> str:
        return super().format(record).replace(self._token, "***")


def setup_logging(settings: Settings) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_RedactingFormatter(settings.bot_token))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(settings.log_level)
    for noisy in ("aiohttp", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


async def _ensure_default_channel(bot: Bot, db: Database, settings: Settings) -> None:
    """Use DEFAULT_CHANNEL from .env only when no channel is stored yet."""
    if settings.default_channel is None or await db.get_channel() is not None:
        return
    identifier = parse_channel_identifier(settings.default_channel)
    if identifier is None:
        logger.warning("DEFAULT_CHANNEL is not a valid @username or -100… ID; ignoring it.")
        return
    try:
        info = await check_channel_access(bot, identifier)
    except ChannelError as exc:
        logger.warning("DEFAULT_CHANNEL could not be used: %s", exc)
        return
    await db.set_channel(info.chat_id, info.title, info.username)
    logger.info("Destination channel initialised from DEFAULT_CHANNEL: %s", info.title)


async def main() -> None:
    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        raise SystemExit(1) from None

    setup_logging(settings)
    logger.info("Starting %s", BOT_NAME)

    db = Database(settings.db_path, redact=[settings.bot_token])
    await db.connect()
    await db.sync_admins(settings.admin_ids)
    await db.prune_processed_updates(keep_days=7)

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True),
    )
    dp = Dispatcher(
        storage=MemoryStorage(),
        db=db,
        settings=settings,
        started_at=time.monotonic(),
    )
    dp.update.outer_middleware(AccessMiddleware(db))
    dp.include_router(start.router)
    dp.include_router(admin.router)
    dp.include_router(video.router)
    dp.include_router(photo.router)  # keep after video: contains the catch-all handler
    dp.include_router(errors.router)

    try:
        me = await bot.get_me()
        logger.info("Connected as @%s (id=%s)", me.username, me.id)
        try:
            await bot.set_my_commands(COMMANDS)
        except TelegramAPIError:
            logger.warning("Could not register the command menu.")
        await _ensure_default_channel(bot, db, settings)
        await dp.start_polling(bot, allowed_updates=["message"])
    finally:
        await bot.session.close()
        await db.close()
        logger.info("Bot stopped.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass

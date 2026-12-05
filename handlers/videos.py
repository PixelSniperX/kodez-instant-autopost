"""Video and GIF handlers. They share the same flow as photos (see handlers/photo.py)."""
from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.types import Message

from config import Settings
from database import Database
from handlers.photo import process_media

router = Router(name="video")


@router.message(F.video)
async def on_video(message: Message, bot: Bot, db: Database, settings: Settings) -> None:
    await process_media(message, bot, db, settings, kind="video", file_id=message.video.file_id)


@router.message(F.animation)
async def on_animation(message: Message, bot: Bot, db: Database, settings: Settings) -> None:
    await process_media(
        message, bot, db, settings, kind="animation", file_id=message.animation.file_id
    )

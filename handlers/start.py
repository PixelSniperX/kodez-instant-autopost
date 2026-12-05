"""/start, /help and /cancel."""
from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from config import BOT_NAME, BRAND_TAGLINE

router = Router(name="start")

HELP_TEXT = (
    "<b>How to use</b>\n"
    "1. Send me a <b>photo</b>, <b>video</b> or <b>GIF</b>.\n"
    "2. Put a link (http:// or https://) in its <b>caption</b>.\n"
    "3. I publish it to your channel <b>immediately</b> with two stacked buttons: "
    "<b>බලන්න</b> and <b>Download</b>, both opening your link.\n\n"
    "The caption and the link text are never shown in the post. "
    "If you include several links, only the first valid one is used.\n\n"
    "<b>Commands</b>\n"
    "/start - welcome message\n"
    "/help - this help\n"
    "/status - bot status and destination channel\n"
    "/setchannel - set the destination channel\n"
    "/test - check that the bot can post to the channel\n"
    "/stats - successful and failed post counts\n"
    "/cancel - cancel the current operation"
)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        f"👋 <b>{BOT_NAME}</b>\n<i>{BRAND_TAGLINE}</i>\n\n"
        "Send a photo, video or GIF with a link in the caption and I will post it to your channel "
        "instantly, with inline buttons.\n\n"
        "First time here? Run /setchannel to choose your channel, then /test to verify access.\n\n"
        + HELP_TEXT
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(HELP_TEXT)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    if await state.get_state() is None:
        await message.answer("Nothing to cancel.")
        return
    await state.clear()
    await message.answer("✅ Operation cancelled.")

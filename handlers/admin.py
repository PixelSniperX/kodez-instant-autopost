"""Admin commands: /status, /setchannel, /test, /stats."""
from __future__ import annotations

import time

from aiogram import Bot, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, MessageOriginChannel

from config import BOT_NAME
from database import Database
from services.publisher import (
    ChannelError,
    check_channel_access,
    parse_channel_identifier,
    send_and_remove_test_message,
)
from utils import esc, format_ts, human_duration

router = Router(name="admin")

SETCHANNEL_PROMPT = (
    "📢 Send the destination channel in one of these ways:\n"
    "• its @username (public channel), e.g. <code>@mychannel</code>\n"
    "• its numeric ID, e.g. <code>-1001234567890</code>\n"
    "• forward any post from the channel to me\n\n"
    "The bot must already be an administrator of the channel with the "
    "<b>Post messages</b> permission. Send /cancel to abort."
)


class SetChannel(StatesGroup):
    waiting = State()


def _channel_label(title: str, username: str | None, chat_id: int) -> str:
    handle = f" (@{esc(username)})" if username else " (private)"
    return f"<b>{esc(title)}</b>{handle} <code>{chat_id}</code>"


async def _apply_channel(
    message: Message, identifier: int | str, bot: Bot, db: Database, state: FSMContext
) -> None:
    try:
        info = await check_channel_access(bot, identifier)
    except ChannelError as exc:
        await message.answer(f"❌ {esc(exc)}\n\nFix the problem and send the channel again, or /cancel.")
        return
    await db.set_channel(info.chat_id, info.title, info.username)
    await state.clear()
    note = (
        ""
        if info.username
        else "\n\nℹ️ This is a private channel: posts work normally, but Telegram has no public "
        "link for them. You will get a members-only link in confirmations instead."
    )
    await message.answer(
        f"✅ Destination channel saved:\n{_channel_label(info.title, info.username, info.chat_id)}\n"
        f"Use /test to run a posting test.{note}"
    )


@router.message(Command("setchannel"))
async def cmd_setchannel(
    message: Message, command: CommandObject, state: FSMContext, bot: Bot, db: Database
) -> None:
    if command.args:
        identifier = parse_channel_identifier(command.args)
        if identifier is None:
            await message.answer(
                "❌ I could not read that channel.\n\n" + SETCHANNEL_PROMPT
            )
            await state.set_state(SetChannel.waiting)
            return
        await _apply_channel(message, identifier, bot, db, state)
        return
    await state.set_state(SetChannel.waiting)
    await message.answer(SETCHANNEL_PROMPT)


@router.message(Command("status"))
async def cmd_status(message: Message, bot: Bot, db: Database, started_at: float) -> None:
    me = await bot.me()
    channel = await db.get_channel()
    stats = await db.get_stats()
    admins = await db.admin_count()
    channel_text = (
        _channel_label(channel.title, channel.username, channel.chat_id)
        if channel
        else "not configured (use /setchannel)"
    )
    await message.answer(
        f"🟢 <b>{BOT_NAME}</b> is online\n"
        f"🤖 @{esc(me.username)}\n"
        f"⏱ Uptime: {human_duration(time.monotonic() - started_at)}\n"
        f"📢 Channel: {channel_text}\n"
        f"👤 Admins: {admins}\n\n"
        f"✅ Successful posts: {stats.success}\n"
        f"❌ Failed posts: {stats.failed}\n"
        f"🕒 Last post: {format_ts(stats.last_success_at)}"
    )


@router.message(Command("stats"))
async def cmd_stats(message: Message, db: Database) -> None:
    stats = await db.get_stats()
    total = stats.success + stats.failed
    rate = f"{stats.success * 100 / total:.1f}%" if total else "—"
    errors = await db.recent_errors(3)
    lines = [
        "📊 <b>Statistics</b>",
        f"✅ Successful posts: {stats.success}",
        f"❌ Failed posts: {stats.failed}",
        f"📈 Success rate: {rate}",
        f"🗓 Last 24h: {stats.success_24h} ok / {stats.failed_24h} failed",
        f"🕒 Last success: {format_ts(stats.last_success_at)}",
        f"🕒 Last failure: {format_ts(stats.last_failure_at)}",
    ]
    if errors:
        lines.append("\n<b>Recent errors</b>")
        for created, context, text in errors:
            lines.append(f"• {format_ts(created)} [{esc(context)}] {esc(text[:120])}")
    await message.answer("\n".join(lines))


@router.message(Command("test"))
async def cmd_test(message: Message, bot: Bot, db: Database) -> None:
    channel = await db.get_channel()
    if channel is None:
        await message.answer("⚠️ No channel configured yet. Use /setchannel first.")
        return
    progress = await message.answer("🔎 Testing channel access…")
    try:
        info = await check_channel_access(bot, channel.chat_id)
        deleted = await send_and_remove_test_message(bot, info.chat_id)
    except ChannelError as exc:
        await db.log_error("test", str(exc))
        await progress.edit_text(f"❌ Channel test failed:\n{esc(exc)}")
        return
    if info.title != channel.title or info.username != channel.username:
        await db.set_channel(info.chat_id, info.title, info.username)
    extra = "" if deleted else "\n⚠️ The test message could not be deleted. Please remove it manually."
    await progress.edit_text(
        f"✅ Channel test passed for {_channel_label(info.title, info.username, info.chat_id)}.\n"
        f"The bot can post there.{extra}"
    )


@router.message(SetChannel.waiting)
async def on_channel_input(message: Message, bot: Bot, db: Database, state: FSMContext) -> None:
    """Handles the reply to /setchannel. Any message type is consumed here, nothing gets published."""
    identifier: int | str | None = None
    origin = message.forward_origin
    if isinstance(origin, MessageOriginChannel):
        identifier = origin.chat.id
    elif message.text:
        identifier = parse_channel_identifier(message.text)

    if identifier is None:
        await message.answer("❌ I could not read a channel from that.\n\n" + SETCHANNEL_PROMPT)
        return
    await _apply_channel(message, identifier, bot, db, state)

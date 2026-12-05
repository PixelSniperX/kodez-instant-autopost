"""Publishing and channel-access logic. Every publish happens immediately, in one API call."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Literal

from aiogram import Bot
from aiogram.enums import ChatType
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.types import ChatMemberAdministrator, ChatMemberOwner

from keyboards.inline import build_post_keyboard

logger = logging.getLogger(__name__)


class ChannelError(Exception):
    """A problem with the destination channel, with a message that is safe to show to admins."""


@dataclass(frozen=True, slots=True)
class ChannelInfo:
    chat_id: int
    title: str
    username: str | None


@dataclass(frozen=True, slots=True)
class PublishOutcome:
    ok: bool
    message_id: int | None = None
    chat_username: str | None = None
    error: str | None = None
    # True when a network failure happened and Telegram may still have delivered the post.
    delivery_uncertain: bool = False


# ---------------------------------------------------------------------- error mapping
def explain_telegram_error(exc: TelegramAPIError) -> str:
    """Translate a Telegram/aiogram exception into an actionable message (no secrets)."""
    if isinstance(exc, TelegramRetryAfter):
        return f"Telegram rate limit reached. Please try again in {exc.retry_after} seconds."
    if isinstance(exc, TelegramForbiddenError):
        return (
            "The bot is not allowed to post in this channel. Add it as a channel administrator "
            "with the “Post messages” permission."
        )
    if isinstance(exc, TelegramNetworkError):
        return "Network problem while contacting Telegram."
    if isinstance(exc, TelegramBadRequest):
        text = (exc.message or "").lower()
        if "chat not found" in text:
            return (
                "Channel not found. Check the @username / ID and make sure the bot has been "
                "added to the channel as an administrator."
            )
        if "not enough rights" in text or "have no rights" in text or "need administrator" in text:
            return "The bot lacks the “Post messages” permission in this channel."
        if "button_url_invalid" in text:
            return "Telegram rejected the URL for the inline buttons. Check that the link is valid."
        if "wrong file identifier" in text or "wrong remote file" in text:
            return "Telegram could not use this file. Please send it again."
        if "message to delete not found" in text:
            return "The test message was already removed."
        return f"Telegram rejected the request: {exc.message}"
    return f"Telegram error: {exc.message}"


# ---------------------------------------------------------------------- channel helpers
def parse_channel_identifier(raw: str) -> int | str | None:
    """Parse '@name', 't.me/name', 't.me/c/<id>/..' or '-100…' into a value for the Bot API."""
    text = raw.strip()
    if not text:
        return None
    if re.fullmatch(r"-100\d{5,15}", text):
        return int(text)
    private = re.search(r"(?:https?://)?t\.me/c/(\d{5,15})", text, re.IGNORECASE)
    if private:
        return int(f"-100{private.group(1)}")
    username = re.fullmatch(r"@([A-Za-z][A-Za-z0-9_]{3,31})", text)
    if username:
        return f"@{username.group(1)}"
    link = re.fullmatch(
        r"(?:https?://)?(?:t|telegram)\.me/([A-Za-z][A-Za-z0-9_]{3,31})/?", text, re.IGNORECASE
    )
    if link:
        return f"@{link.group(1)}"
    return None


async def check_channel_access(bot: Bot, identifier: int | str) -> ChannelInfo:
    """Verify that ``identifier`` is a channel where the bot can post. Raises ChannelError."""
    try:
        chat = await bot.get_chat(identifier)
        if chat.type != ChatType.CHANNEL:
            raise ChannelError("That chat is not a channel. Please provide a channel.")
        me = await bot.me()
        member = await bot.get_chat_member(chat.id, me.id)
    except ChannelError:
        raise
    except TelegramAPIError as exc:
        raise ChannelError(explain_telegram_error(exc)) from exc

    if isinstance(member, ChatMemberOwner):
        pass
    elif isinstance(member, ChatMemberAdministrator):
        if not member.can_post_messages:
            raise ChannelError(
                "The bot is an administrator but does not have the “Post messages” permission."
            )
    else:
        raise ChannelError("The bot is not an administrator of this channel. Add it as an admin first.")

    return ChannelInfo(chat_id=chat.id, title=chat.title or str(chat.id), username=chat.username)


def build_post_links(
    chat_id: int, message_id: int, username: str | None
) -> tuple[str | None, str | None]:
    """Return (public_link, members_only_link). Private channels have no public link."""
    if username:
        return f"https://t.me/{username}/{message_id}", None
    raw = str(chat_id)
    if raw.startswith("-100"):
        return None, f"https://t.me/c/{raw[4:]}/{message_id}"
    return None, None


async def send_and_remove_test_message(bot: Bot, chat_id: int) -> bool:
    """Post a silent test message and delete it. Returns True if it was deleted again."""
    try:
        sent = await bot.send_message(
            chat_id,
            "🧪 KODEZ connectivity test. This message will be deleted immediately.",
            disable_notification=True,
        )
    except TelegramAPIError as exc:
        raise ChannelError(explain_telegram_error(exc)) from exc
    try:
        await bot.delete_message(chat_id, sent.message_id)
        return True
    except TelegramAPIError as exc:
        logger.warning("Test message could not be deleted: %s", exc.message)
        return False


# ---------------------------------------------------------------------- publishing
MediaKind = Literal["photo", "video", "animation"]


async def publish_media(
    bot: Bot, chat_id: int, kind: MediaKind, file_id: str, url: str
) -> PublishOutcome:
    """Publish a photo, video or GIF (no caption) with the two stacked URL buttons.

    The media is re-sent by Telegram file ID, so nothing is downloaded or re-encoded.
    Success is only reported when Telegram confirms the post.
    """
    markup = build_post_keyboard(url)
    try:
        if kind == "video":
            sent = await bot.send_video(chat_id=chat_id, video=file_id, reply_markup=markup)
        elif kind == "animation":
            sent = await bot.send_animation(chat_id=chat_id, animation=file_id, reply_markup=markup)
        else:
            sent = await bot.send_photo(chat_id=chat_id, photo=file_id, reply_markup=markup)
    except TelegramNetworkError:
        logger.warning("Network error while publishing; delivery status is unknown.")
        return PublishOutcome(
            ok=False,
            error="Network problem while contacting Telegram.",
            delivery_uncertain=True,
        )
    except TelegramAPIError as exc:
        logger.warning("Telegram rejected the post: %s", exc.message)
        return PublishOutcome(ok=False, error=explain_telegram_error(exc))

    return PublishOutcome(ok=True, message_id=sent.message_id, chat_username=sent.chat.username)

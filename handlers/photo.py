"""Photo handler and the shared media flow (photo / video / GIF): validate the caption URL and
publish to the channel immediately."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from aiogram import Bot, F, Router
from aiogram.types import Message

from config import Settings
from database import Database
from services.publisher import MediaKind, build_post_links, publish_media
from services.url_validator import find_urls
from utils import esc

logger = logging.getLogger(__name__)
router = Router(name="photo")

_ALBUM_NOTICES: dict[str, float] = {}
_ALBUM_NOTICE_TTL = 120.0

LABELS: dict[str, str] = {"photo": "photo", "video": "video", "animation": "GIF"}


def _album_notice_needed(media_group_id: str | None) -> bool:
    """For albums, only the first rejected photo triggers a reply (avoids message spam)."""
    if not media_group_id:
        return True
    now = time.monotonic()
    for key in [k for k, t in _ALBUM_NOTICES.items() if now - t > _ALBUM_NOTICE_TTL]:
        del _ALBUM_NOTICES[key]
    if media_group_id in _ALBUM_NOTICES:
        return False
    _ALBUM_NOTICES[media_group_id] = now
    return True


@router.message(F.photo)
async def on_photo(message: Message, bot: Bot, db: Database, settings: Settings) -> None:
    await process_media(message, bot, db, settings, kind="photo", file_id=message.photo[-1].file_id)


async def process_media(
    message: Message,
    bot: Bot,
    db: Database,
    settings: Settings,
    *,
    kind: MediaKind,
    file_id: str,
) -> None:
    """Validate and publish one photo/video/GIF immediately. Used by the photo and video handlers."""
    label = LABELS[kind]
    admin_id = message.from_user.id if message.from_user else None

    # Messages that sat in Telegram's backlog while the bot was offline are not published late.
    if settings.stale_message_seconds:
        age = (datetime.now(timezone.utc) - message.date).total_seconds()
        if age > settings.stale_message_seconds:
            await message.answer(
                f"⌛ <b>Not published.</b> This {label} was sent while the bot was offline or "
                "unreachable. Please send it again to publish it now."
            )
            return

    caption = message.caption or ""
    if not caption.strip():
        if _album_notice_needed(message.media_group_id):
            extra = (
                f"\nℹ️ Albums are not supported: send each {label} as its own message, with its own link."
                if message.media_group_id
                else ""
            )
            await message.answer(
                f"❌ <b>Not published.</b> The {label} has no caption.\n"
                f"Send the {label} again with a link (http:// or https://) in the caption."
                + extra
            )
        return

    scan = find_urls(caption, message.caption_entities)
    if not scan.valid:
        hint = ""
        if scan.invalid:
            shown = ", ".join(f"<code>{esc(u[:60])}</code>" for u in scan.invalid[:3])
            hint = f"\nRejected: {shown}"
        await message.answer(
            "❌ <b>Not published.</b> No valid link found in the caption.\n"
            "Links must start with <code>http://</code> or <code>https://</code>." + hint
        )
        return

    channel = await db.get_channel()
    if channel is None:
        await message.answer("⚠️ <b>Not published.</b> No destination channel is set. Use /setchannel first.")
        return

    url = scan.valid[0]
    outcome = await publish_media(bot, channel.chat_id, kind, file_id, url)

    if not outcome.ok:
        error = outcome.error or "Unknown error."
        try:
            await db.record_post(
                success=False,
                admin_id=admin_id,
                channel_id=channel.chat_id,
                message_id=None,
                url=url,
                error=error,
            )
            await db.log_error("publish", error)
        except Exception:  # noqa: BLE001
            logger.exception("Could not store the failed post record.")
        if outcome.delivery_uncertain:
            await message.answer(
                f"⚠️ <b>Could not confirm publication.</b>\n{esc(error)}\n"
                "The post may or may not have reached the channel. Check the channel before "
                "sending again, to avoid a duplicate."
            )
        else:
            await message.answer(f"❌ <b>Not published.</b>\n{esc(error)}")
        return

    # Telegram confirmed the post. Statistics problems must never hide that fact.
    stored = True
    try:
        await db.record_post(
            success=True,
            admin_id=admin_id,
            channel_id=channel.chat_id,
            message_id=outcome.message_id,
            url=url,
        )
    except Exception:  # noqa: BLE001
        stored = False
        logger.exception("Post was published but the statistics record failed.")

    username = outcome.chat_username or channel.username
    public_link, members_link = build_post_links(channel.chat_id, outcome.message_id or 0, username)
    lines = [f"✅ {label.capitalize() if label != 'GIF' else 'GIF'} <b>published</b> to <b>{esc(channel.title)}</b>."]
    if public_link:
        lines.append(f"🔗 {esc(public_link)}")
    elif members_link:
        lines.append(
            "🔒 Private channel: Telegram provides no public post link. "
            f"Members-only link: {esc(members_link)}"
        )
    else:
        lines.append(f"🆔 Message ID: {outcome.message_id}")
    if len(scan.valid) > 1:
        lines.append(
            f"ℹ️ {len(scan.valid)} links were found. Only the first valid link was used:\n"
            f"<code>{esc(url)}</code>"
        )
    if not stored:
        lines.append("⚠️ The post is live, but saving statistics failed (see server logs).")
    await message.answer("\n".join(lines))


@router.message()
async def on_unsupported(message: Message) -> None:
    text = message.text or ""
    if text.startswith("/"):
        await message.answer("❓ Unknown command. Send /help to see what I can do.")
    elif message.text:
        await message.answer(
            "❌ Text messages are not published.\n"
            "Send a <b>photo</b> or <b>video</b> with a link (http:// or https://) in its caption."
        )
    else:
        await message.answer(
            f"❌ Unsupported message type (<code>{esc(message.content_type)}</code>).\n"
            "Please send a <b>photo</b>, <b>video</b> or <b>GIF</b> with a link in its caption. "
            "If you sent it as a file, send it again as regular media (not as a file/document)."
        )

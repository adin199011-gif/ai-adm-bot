"""One morning message a day to students who have mistakes due for review."""
from __future__ import annotations

import asyncio
import logging
import time

from telegram.error import Forbidden
from telegram.ext import CommandHandler

log = logging.getLogger("ai-adm")

BOT = None
FROM_HOUR, TO_HOUR = 8, 21  # local time (TZ=Asia/Baghdad in the workflow)


def _conn():
    conn = BOT._db()
    BOT._wrong_db(conn)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS nudges ("
        "user_id INTEGER PRIMARY KEY, last_day TEXT NOT NULL DEFAULT '', off INTEGER NOT NULL DEFAULT 0)"
    )
    return conn


def pending(today: str, now: float) -> list:
    """(user_id, number of due rows) for users not yet told today."""
    conn = _conn()
    try:
        return conn.execute(
            "SELECT w.user_id, COUNT(*) FROM wrongq w LEFT JOIN nudges n ON n.user_id = w.user_id "
            "WHERE w.due <= ? AND COALESCE(n.off, 0) = 0 AND COALESCE(n.last_day, '') <> ? "
            "GROUP BY w.user_id",
            (now, today),
        ).fetchall()
    finally:
        conn.close()


def _set(user_id: int, column: str, value) -> None:
    assert column in ("last_day", "off")
    conn = _conn()
    try:
        conn.execute(
            f"INSERT INTO nudges (user_id, {column}) VALUES (?, ?) "
            f"ON CONFLICT(user_id) DO UPDATE SET {column} = excluded.{column}",
            (user_id, value),
        )
        conn.commit()
    finally:
        conn.close()


def _may_message(user_id: int) -> bool:
    if BOT.is_banned(user_id):
        return False
    return not BOT.ALLOWED_USER_IDS or user_id in BOT.ALLOWED_USER_IDS


async def send_due(telegram_bot, now: float | None = None) -> int:
    now = time.time() if now is None else now
    local = time.localtime(now)
    if not FROM_HOUR <= local.tm_hour < TO_HOUR:
        return 0
    today = time.strftime("%Y-%m-%d", local)
    sent = 0
    for user_id, count in pending(today, now):
        if not _may_message(user_id):
            continue
        _set(user_id, "last_day", today)  # first, so a failure can't repeat all day
        try:
            await telegram_bot.send_message(
                chat_id=user_id,
                text=(
                    f"🌤 صباح المراجعة! عندك {count} مجموعة أسئلة غلطت بيها وصار وقتها.\n"
                    "٥ دقايق تكفي: /review\n\nلإيقاف التذكير: /nudge off"
                ),
            )
            sent += 1
        except Forbidden:
            _set(user_id, "off", 1)  # the user blocked the bot or never opened it
        except Exception:
            log.warning("review nudge failed", exc_info=True)
        await asyncio.sleep(0.1)
    return sent


async def loop(application) -> None:
    while True:
        try:
            await send_due(application.bot)
        except Exception:
            log.exception("nudge loop failed")
        await asyncio.sleep(900)


async def cmd_nudge(update, context) -> None:
    if not BOT.allowed(update):
        return await BOT.deny(update)
    BOT.touch_user(update)
    arg = (context.args[0] if context.args else "").lower()
    if arg not in ("on", "off"):
        await update.message.reply_text("تذكير المراجعة اليومي: /nudge on للتشغيل، /nudge off للإيقاف.")
        return
    _set(update.effective_user.id, "off", 0 if arg == "on" else 1)
    await update.message.reply_text("تم تشغيل التذكير ✅" if arg == "on" else "تم إيقاف التذكير.")


def register(app, bot_module) -> None:
    global BOT
    BOT = bot_module
    app.add_handler(CommandHandler("nudge", cmd_nudge))

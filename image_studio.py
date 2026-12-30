"""Image styles, aspect ratios and per-user preferences for AI ADM.

bot.py passes itself to register(), so this file never does `import bot`
(which would load bot.py a second time).
"""
from __future__ import annotations

import asyncio
import io
import logging
import os
import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import CallbackQueryHandler, CommandHandler

log = logging.getLogger("ai-adm")

BOT = None  # the running bot.py module
DAILY_IMAGES = int(os.environ.get("IMG_DAILY_LIMIT") or 30)
KEEP_JOBS = 30

# key: (button label, text put before the description)
STYLES = {
    "auto": ("✨ تلقائي", ""),
    "real": ("📷 واقعي", "Highly detailed photorealistic photograph, natural light, 85mm lens, sharp focus"),
    "medical": ("🧬 طبي تعليمي", "Highly detailed medical textbook illustration, accurate anatomy, clean white background, soft colors, no text, no labels"),
    "cartoon": ("🧸 كرتون", "Highly detailed friendly cartoon illustration, bold clean outlines, bright flat colors"),
    "anime": ("🌸 أنمي", "Highly detailed anime artwork, cel shading, vivid colors, cinematic lighting"),
    "3d": ("🧊 ثلاثي الأبعاد", "Highly detailed 3D render, soft studio lighting, smooth materials, depth of field"),
    "water": ("🎨 ألوان مائية", "Highly detailed watercolor painting, soft washes, visible paper texture"),
    "sketch": ("✏️ رسم رصاص", "Highly detailed pencil sketch, hand drawn, fine shading, white paper"),
}
RATIOS = {"1:1": "مربع", "4:5": "منشور", "9:16": "ستوري", "16:9": "عريض"}


def _conn():
    conn = BOT._db()
    conn.execute(
        "CREATE TABLE IF NOT EXISTS img_prefs ("
        "user_id INTEGER PRIMARY KEY, style TEXT NOT NULL DEFAULT 'auto', ratio TEXT NOT NULL DEFAULT '1:1')"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS img_jobs ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, "
        "prompt TEXT NOT NULL, english TEXT NOT NULL, ts REAL NOT NULL)"
    )
    conn.execute("CREATE TABLE IF NOT EXISTS img_log (user_id INTEGER NOT NULL, ts REAL NOT NULL)")
    return conn


def _query(sql: str, args: tuple = ()) -> list:
    conn = _conn()
    try:
        rows = conn.execute(sql, args).fetchall()
        conn.commit()
        return rows
    finally:
        conn.close()


def get_prefs(user_id: int) -> tuple[str, str]:
    rows = _query("SELECT style, ratio FROM img_prefs WHERE user_id = ?", (user_id,))
    style, ratio = rows[0] if rows else ("auto", "1:1")
    return (style if style in STYLES else "auto"), (ratio if ratio in RATIOS else "1:1")


def set_pref(user_id: int, field: str, value: str) -> None:
    if (field == "style" and value not in STYLES) or (field == "ratio" and value not in RATIOS):
        return
    column = "style" if field == "style" else "ratio"
    _query(
        f"INSERT INTO img_prefs (user_id, {column}) VALUES (?, ?) "
        f"ON CONFLICT(user_id) DO UPDATE SET {column} = excluded.{column}",
        (user_id, value),
    )


def _save_job(user_id: int, prompt: str, english: str) -> int:
    conn = _conn()
    try:
        cur = conn.execute(
            "INSERT INTO img_jobs (user_id, prompt, english, ts) VALUES (?, ?, ?, ?)",
            (user_id, prompt[:1500], english[:1500], time.time()),
        )
        job_id = cur.lastrowid
        conn.execute(
            "DELETE FROM img_jobs WHERE user_id = ? AND id NOT IN "
            "(SELECT id FROM img_jobs WHERE user_id = ? ORDER BY id DESC LIMIT ?)",
            (user_id, user_id, KEEP_JOBS),
        )
        conn.commit()
        return job_id
    finally:
        conn.close()


def _load_job(job_id: int, user_id: int):
    rows = _query(
        "SELECT prompt, english FROM img_jobs WHERE id = ? AND user_id = ?", (job_id, user_id)
    )
    return rows[0] if rows else None


def over_image_limit(user_id: int) -> bool:
    rows = _query(
        "SELECT COUNT(*) FROM img_log WHERE user_id = ? AND ts >= ?", (user_id, time.time() - 86400)
    )
    return rows[0][0] >= DAILY_IMAGES


def _log_image(user_id: int) -> None:
    now = time.time()
    _query("DELETE FROM img_log WHERE ts < ?", (now - 86400,))
    _query("INSERT INTO img_log (user_id, ts) VALUES (?, ?)", (user_id, now))


def crop_to_ratio(data: bytes, ratio: str) -> bytes:
    """Center-crop, so every provider gives the same shape."""
    if ratio == "1:1" or ratio not in RATIOS:
        return data
    try:
        from PIL import Image

        img = Image.open(io.BytesIO(data)).convert("RGB")
        rw, rh = (int(x) for x in ratio.split(":"))
        w, h = img.size
        if w * rh > h * rw:
            new_w, new_h = h * rw // rh, h
        else:
            new_w, new_h = w, w * rh // rw
        left, top = (w - new_w) // 2, (h - new_h) // 2
        buf = io.BytesIO()
        img.crop((left, top, left + new_w, top + new_h)).save(buf, "JPEG", quality=94)
        return buf.getvalue()
    except Exception:
        log.warning("crop failed", exc_info=True)
        return data


def build_prompt(english: str, style: str, ratio: str) -> str:
    prefix = STYLES.get(style, STYLES["auto"])[1]
    text = f"{prefix}. Subject: {english}" if prefix else english
    if ratio != "1:1":
        text += ". Main subject centered with generous empty margins around it"
    return text


def _main_keyboard(job_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🔁 نسخة ثانية", callback_data=f"img:again:{job_id}"),
        InlineKeyboardButton("🎨 الأسلوب", callback_data=f"img:styles:{job_id}"),
        InlineKeyboardButton("📐 المقاس", callback_data=f"img:ratios:{job_id}"),
    ]])


def _picker(kind: str, job_id: int) -> InlineKeyboardMarkup:
    if kind == "styles":
        items = [(label, f"img:s:{job_id}:{key}") for key, (label, _) in STYLES.items()]
    else:
        items = [(f"{label} {key}", f"img:r:{job_id}:{key}") for key, label in RATIOS.items()]
    buttons = [InlineKeyboardButton(t, callback_data=d) for t, d in items]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    if job_id:
        rows.append([InlineKeyboardButton("↩️ رجوع", callback_data=f"img:back:{job_id}")])
    return InlineKeyboardMarkup(rows)


async def send_image(message, user_id: int, prompt: str, english: str | None = None) -> bool:
    """Generate and reply with buttons. Returns False if no image was sent."""
    if over_image_limit(user_id) and not _is_admin_id(user_id):
        await message.reply_text(f"وصلت حد الصور اليومي ({DAILY_IMAGES}). جرب باچر.")
        return False
    style, ratio = get_prefs(user_id)
    try:
        if english is None:
            english = await BOT.to_english(prompt)
        data = await BOT.make_image(build_prompt(english, style, ratio))
        data = await asyncio.to_thread(crop_to_ratio, data, ratio)
        job_id = _save_job(user_id, prompt, english)
        _log_image(user_id)
        label = STYLES[style][0]
        await message.reply_photo(
            photo=data,
            caption=f"🎨 {prompt[:200]}\n{label} · {ratio}",
            reply_markup=_main_keyboard(job_id),
        )
        return True
    except Exception as e:
        BOT.record_error("img-studio", str(e))
        await message.reply_text(f"ما كدرت أولّد الصورة: {e}")
        return False


def _is_admin_id(user_id: int) -> bool:
    return bool(BOT.ADMIN_ID) and user_id == BOT.ADMIN_ID


async def on_button(update, context) -> None:
    query = update.callback_query
    user_id = query.from_user.id
    parts = (query.data or "").split(":", 3)
    if not BOT.allowed(update) or len(parts) < 3 or not parts[2].isdigit():
        await query.answer()
        return
    action, job_id = parts[1], int(parts[2])
    value = parts[3] if len(parts) > 3 else ""
    job = _load_job(job_id, user_id) if job_id else None
    if job_id and job is None:
        await query.answer("هاي الأزرار لصاحب الصورة، أو الصورة قديمة. اطلب صورة جديدة.", show_alert=True)
        return
    if action in ("styles", "ratios"):
        await query.answer()
        await query.edit_message_reply_markup(_picker(action, job_id))
        return
    if action == "back":
        await query.answer()
        await query.edit_message_reply_markup(_main_keyboard(job_id))
        return
    if action in ("s", "r"):
        set_pref(user_id, "style" if action == "s" else "ratio", value)
    if job is None:  # picked from /style, nothing to redraw
        await query.answer("انحفظ ✅ صورك الجاية بهذا الاختيار")
        return
    await query.answer("دا أرسم…")
    if action != "again":
        await query.edit_message_reply_markup(_main_keyboard(job_id))
    await BOT.typing(context, query.message.chat_id)
    await send_image(query.message, user_id, job[0], job[1])


async def cmd_style(update, context) -> None:
    if not BOT.allowed(update):
        return await BOT.deny(update)
    BOT.touch_user(update)
    style, ratio = get_prefs(update.effective_user.id)
    await update.message.reply_text(
        f"أسلوبك الحالي: {STYLES[style][0]} · {ratio}\nاختار الأسلوب:", reply_markup=_picker("styles", 0)
    )
    await update.message.reply_text("واختار المقاس:", reply_markup=_picker("ratios", 0))


def register(app, bot_module) -> None:
    """Call BEFORE the catch-all CallbackQueryHandler."""
    global BOT
    BOT = bot_module
    app.add_handler(CallbackQueryHandler(on_button, pattern=r"^img:"))
    app.add_handler(CommandHandler("style", cmd_style))

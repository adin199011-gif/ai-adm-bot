"""Interactive follow-up buttons under long bot replies in private chats."""
from __future__ import annotations

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import CallbackQueryHandler

log = logging.getLogger("ai-adm")

BOT = None
CHAT_STATE: dict[int, str] = {}
MAX_STATE = 200
MIN_CHARS = 200


def _last_user_text(chat_id: int) -> str:
    try:
        for item in reversed(BOT.get_history(chat_id)):
            if item.get("role") == "user":
                parts = item.get("parts") or []
                txt = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
                if txt:
                    return txt
    except Exception:
        pass
    return ""


def _is_arabic(chat_id: int, text: str) -> bool:
    sample = _last_user_text(chat_id) or text or ""
    return bool(BOT.ARABIC_RE.search(sample))


def _buttons(is_ar: bool) -> InlineKeyboardMarkup:
    if is_ar:
        row = [
            InlineKeyboardButton("✂️ اختصره أكثر", callback_data="sb:short"),
            InlineKeyboardButton("💡 عطني مثال", callback_data="sb:ex"),
            InlineKeyboardButton("📝 اختبرني بيه", callback_data="sb:quiz"),
        ]
    else:
        row = [
            InlineKeyboardButton("✂️ Shorter", callback_data="sb:short"),
            InlineKeyboardButton("💡 Give example", callback_data="sb:ex"),
            InlineKeyboardButton("📝 Quiz me", callback_data="sb:quiz"),
        ]
    return InlineKeyboardMarkup([row])


def _remember(chat_id: int, text: str) -> None:
    CHAT_STATE[chat_id] = text[:6000]
    if len(CHAT_STATE) > MAX_STATE:
        CHAT_STATE.pop(next(iter(CHAT_STATE)))


def _get_last_reply(chat_id: int, fallback_msg) -> str:
    if CHAT_STATE.get(chat_id):
        return CHAT_STATE[chat_id]
    try:
        for item in reversed(BOT.get_history(chat_id)):
            if item.get("role") == "model":
                parts = item.get("parts") or []
                txt = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
                if txt:
                    return txt
    except Exception:
        pass
    return (getattr(fallback_msg, "text", None) or "").strip()


async def maybe_attach(req_msg, sent_msg, text: str) -> None:
    """Attach follow-up buttons if reply is >= 200 chars in a private chat."""
    if BOT is None or req_msg is None or sent_msg is None:
        return
    chat = getattr(req_msg, "chat", None)
    if getattr(chat, "type", None) != "private":
        return
    clean = (text or "").strip()
    if len(clean) < MIN_CHARS:
        return
    _remember(req_msg.chat_id, clean)
    try:
        await sent_msg.edit_reply_markup(reply_markup=_buttons(_is_arabic(req_msg.chat_id, clean)))
    except Exception as e:
        if "not modified" not in str(e).lower():
            log.debug("smart_buttons attach skipped: %s", e)


async def on_button(update, context) -> None:
    query = update.callback_query
    if query is None:
        return
    msg = query.message
    if msg is None or not hasattr(msg, "chat_id") or not BOT.allowed(update):
        await query.answer()
        return
    if getattr(getattr(msg, "chat", None), "type", None) != "private":
        await query.answer()
        return
    action = (query.data or "").split(":", 1)[1] if ":" in (query.data or "") else ""
    if action not in ("short", "ex", "quiz"):
        await query.answer()
        return
    BOT.touch_user(update)
    if BOT.over_daily_limit(update):
        await query.answer("وصلت للحد اليومي، جرب باچر.", show_alert=True)
        return

    chat_id = msg.chat_id
    base = _get_last_reply(chat_id, msg)
    if not base:
        await query.answer("ما لكيت النص السابق، أرسل سؤالك من جديد.", show_alert=True)
        return

    await query.answer()
    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except Exception:
        pass
    await BOT.typing(context, chat_id)

    is_ar = _is_arabic(chat_id, base)
    excerpt = base[:3500]

    if action == "short":
        if is_ar:
            prompt = (
                "اختصر الشرح التالي بنقاط قصيرة جداً ومركزة (أقل من 80 كلمة) "
                "مع الحفاظ على الفكرة الأساسية دون مقدمات:\n\n" + excerpt
            )
            note = "✂️ اختصره أكثر (سياق الرد)"
        else:
            prompt = (
                "Summarize the following explanation into very concise bullet points "
                "(under 80 words), keeping all key facts with no intro:\n\n" + excerpt
            )
            note = "✂️ Shorter (reply context)"
        try:
            await BOT.chat_reply_stream(msg, chat_id, [{"text": prompt}], note)
        except Exception as e:
            BOT.record_error("sb-short", str(e))
            await msg.reply_text(f"صار خطأ: {e}")
        return

    if action == "ex":
        if is_ar:
            prompt = (
                "أعطني مثالاً عملياً واحداً واضحاً ومبسطاً يوضح الفكرة التالية لطالب دراسة:\n\n"
                + excerpt
            )
            note = "💡 عطني مثال (سياق الرد)"
        else:
            prompt = (
                "Give one clear, practical study example illustrating the following:\n\n"
                + excerpt
            )
            note = "💡 Give example (reply context)"
        try:
            await BOT.chat_reply_stream(msg, chat_id, [{"text": prompt}], note)
        except Exception as e:
            BOT.record_error("sb-ex", str(e))
            await msg.reply_text(f"صار خطأ: {e}")
        return

    # action == "quiz": interactive MCQ quiz from the bot's last reply
    try:
        q_prompt = BOT.QUIZ_PROMPT + excerpt
        if not is_ar:
            q_prompt = (
                "Write the 5 MCQs and options in English (A/B/C/D and 'Answer: B') "
                "following the exact format below:\n\n" + q_prompt
            )
        raw = await BOT.gemini_generate(
            [{"role": "user", "parts": [{"text": q_prompt}]}],
            max_tokens=2048,
            chat_id=chat_id,
        )
    except Exception as e:
        BOT.record_error("sb-quiz", str(e))
        await msg.reply_text(f"ما كدرت أعمل الأسئلة: {e}")
        return

    qs = BOT.parse_quiz(raw)
    BOT.add_history(chat_id, "user", "📝 اختبرني بيه" if is_ar else "📝 Quiz me")
    BOT.add_history(chat_id, "model", raw[:2000])
    if len(qs) < 2:
        await BOT._reply_chunks(msg, raw[:4000])
        return
    BOT.QUIZ_STATE[chat_id] = {
        "qs": qs,
        "i": 0,
        "score": 0,
        "topic": excerpt.splitlines()[0][:60] or "مراجعة",
    }
    BOT.bump_usage(update.effective_user.id, "quiz")
    intro = (
        f"🎯 اختبار {len(qs)} أسئلة من الشرح السابق:"
        if is_ar
        else f"🎯 {len(qs)}-question quiz from the explanation:"
    )
    await msg.reply_text(intro)
    await BOT.send_quiz_question(context, chat_id, BOT.QUIZ_STATE[chat_id])


def register(app, bot_module) -> None:
    """Call BEFORE the catch-all CallbackQueryHandler."""
    global BOT
    BOT = bot_module
    app.add_handler(CallbackQueryHandler(on_button, pattern=r"^sb:"))

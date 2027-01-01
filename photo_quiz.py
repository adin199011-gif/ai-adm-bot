"""Photo-to-MCQ interactive quiz (/photoquiz, /pq, and photo triggers) for AI ADM."""
from __future__ import annotations

import base64
import logging
import re

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import CallbackQueryHandler, CommandHandler, MessageHandler, filters
from telegram.ext.filters import MessageFilter

log = logging.getLogger("ai-adm")

BOT = None
BATCH_SIZE = 7
BATCH_POOL: dict[int, dict] = {}
PHOTO_CACHE: dict[int, str] = {}

QUIZ_CAP_RE = re.compile(
    r"(?:امتحن|اختبر|اختبار|امتحان|اسئلة|أسئلة|mcq|quiz|test\s*me)",
    re.I,
)

PHOTO_QUIZ_PROMPT = (
    "اقرأ هذه الصورة جيداً واعمل منها امتحان اختيار من متعدد (MCQ) شامل من 25 إلى 40 سؤالاً "
    "(أو أقل فقط إذا كان محتوى الصورة قصيراً جداً).\n"
    "الشروط الإلزامية:\n"
    "- اكتب بلغة مجتوى الصورة (بالعربية إذا كانت عربية، وبالإنجليزي إن كانت إنجليزية).\n"
    "- ممنوع السؤال عن اسم الملف أو الدكتور أو الجامعة أو رقم المحاضرة أو التاريخ.\n"
    "- اتبع هذا الشكل بالضبط دون أي مقدمة أو شرح:\n"
    "1. نص السؤال\n"
    "أ) الخيار الأول\n"
    "ب) الخيار الثاني\n"
    "ج) الخيار الثالث\n"
    "د) الخيار الرابع\n"
    "الإجابة: ب\n\n"
    "(وإذا كانت بالإنجليزية استخدم A) B) C) D) ثم Answer: B في سطر مستقل).\n"
    "- كل سؤال وكل خيار وكل سطر إجابة في سطر مستقل تماماً، ودون أي رموز ** أو *.\n"
    "- قواعد الدقة: التزم بمعلومات الصورة ولا تخترع أرقاماً أو جرعات غير موجودة.\n"
)


class _QuizPhotoFilter(MessageFilter):
    def filter(self, message) -> bool:
        if not getattr(message, "photo", None):
            return False
        chat_id = getattr(message, "chat_id", None)
        if BOT is not None and chat_id in BOT.PENDING and BOT.PENDING[chat_id] in ("quiz", "photoquiz"):
            return True
        cap = (getattr(message, "caption", None) or "").strip()
        if not cap:
            return False
        if any(k in cap for k in ("جدول", "مثله", "مثلها", "مثل هذه")):
            return False
        return bool(QUIZ_CAP_RE.search(cap))


def _remember_photo(chat_id: int, file_id: str) -> None:
    PHOTO_CACHE[chat_id] = file_id
    if len(PHOTO_CACHE) > 100:
        PHOTO_CACHE.pop(next(iter(PHOTO_CACHE)))


async def offer_button(msg, file_id: str) -> None:
    """Optional hook for on_photo: offer a one-tap quiz button under normal photo replies."""
    if msg is None or not file_id:
        return
    _remember_photo(msg.chat_id, file_id)
    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton("🎯 امتحنّي من هذه الصورة", callback_data="pq:last")]]
    )
    try:
        await msg.reply_text("تحب أمتحنك بمحتوى هذه الصورة؟", reply_markup=kb)
    except Exception:
        pass


async def _extract_questions(context, file_id: str, chat_id: int, extra_hint: str = "") -> tuple[str, list[dict]]:
    tg_file = await context.bot.get_file(file_id)
    data = bytes(await tg_file.download_as_bytearray())
    b64 = base64.b64encode(data).decode("ascii")

    prompt = PHOTO_QUIZ_PROMPT
    if extra_hint:
        prompt += f"\nملاحظة المستخدم: {extra_hint[:300]}\n"

    contents = [
        {
            "role": "user",
            "parts": [
                {"inline_data": {"mime_type": "image/jpeg", "data": b64}},
                {"text": prompt},
            ],
        }
    ]
    sys_msg = (
        "أنت مولّد اختبارات MCQ من الصور. أخرج الأسئلة المرقمة والخيارات والإجابة فقط "
        "بلا مقدمات وبلا تنسيق ماركداون."
    )

    models: list[str | None] = [None]
    for m in ("gemini-2.5-flash", "gemini-2.0-flash"):
        if m != BOT.GEMINI_MODEL:
            models.append(m)

    last_err = None
    for m in models:
        try:
            raw = await BOT.gemini_generate(
                contents,
                system=sys_msg,
                max_tokens=8192,
                model=m,
                chat_id=chat_id,
            )
        except Exception as e:
            last_err = e
            continue
        low = (raw or "").lower()
        if any(h in low for h in BOT.VISION_REFUSAL_HINTS):
            last_err = RuntimeError("الموديل لم يقرأ الصورة")
            continue
        qs = BOT.parse_quiz(raw)
        if qs:
            return raw, qs
        last_err = RuntimeError("لم يتم تنسيق الأسئلة بشكل قابل للتحليل")
    if last_err:
        raise last_err
    return "", []


async def _start_batch(context, msg, chat_id: int, user_id: int, raw: str, qs: list[dict]) -> None:
    first = qs[:BATCH_SIZE]
    rest = qs[BATCH_SIZE:]
    BOT.QUIZ_STATE[chat_id] = {
        "qs": first,
        "i": 0,
        "score": 0,
        "topic": "اختبار من صورة",
    }
    BOT.add_history(chat_id, "user", "[امتحان من صورة]")
    BOT.add_history(chat_id, "model", (raw or "")[:2000])
    try:
        BOT.add_topic("photo_quiz", "اختبار من صورة")
        BOT.bump_usage(user_id, "quiz")
    except Exception:
        pass

    if rest:
        BATCH_POOL[chat_id] = {
            "qs": rest,
            "done": len(first),
            "total": len(qs),
        }
        if len(BATCH_POOL) > 80:
            BATCH_POOL.pop(next(iter(BATCH_POOL)))
        kb = InlineKeyboardMarkup(
            [[
                InlineKeyboardButton(
                    f"⏭️ الدفعة التالية ({min(BATCH_SIZE, len(rest))} أسئلة)",
                    callback_data="pq:next",
                ),
                InlineKeyboardButton("🛑 إنهاء", callback_data="pq:stop"),
            ]]
        )
        await msg.reply_text(
            f"🎯 جهّزت لك {len(qs)} سؤالاً من الصورة — نبدأ بالدفعة 1 ({len(first)} أسئلة).\n"
            "بعد ما تخلصها، اضغط زر «الدفعة التالية» تحت للمتابعة:",
            reply_markup=kb,
        )
    else:
        BATCH_POOL.pop(chat_id, None)
        await msg.reply_text(f"🎯 اختبار من الصورة — {len(first)} أسئلة بالأزرار:")

    await BOT.send_quiz_question(context, chat_id, BOT.QUIZ_STATE[chat_id])


async def _run_on_photo(update, context, msg, file_id: str, extra_hint: str = "") -> None:
    chat_id = msg.chat_id
    _remember_photo(chat_id, file_id)
    await BOT.typing(context, chat_id)
    wait_msg = await msg.reply_text("⏳ أقرا الصورة وأجهّز لك أسئلة الاختبار...")
    try:
        raw, qs = await _extract_questions(context, file_id, chat_id, extra_hint)
    except Exception as e:
        BOT.record_error("photo-quiz", str(e))
        await msg.reply_text(f"ما كدرت أطلع اختبار من الصورة: {e}")
        return
    try:
        await wait_msg.delete()
    except Exception:
        pass

    if not qs:
        if (raw or "").strip():
            await BOT._reply_chunks(msg, raw[:4000])
        else:
            await msg.reply_text("ما كدرت أستخرج أسئلة واضحة من الصورة، جرب صورة أوضح.")
        return

    await _start_batch(context, msg, chat_id, update.effective_user.id, raw, qs)


async def on_photo_quiz(update, context) -> None:
    if not BOT.allowed(update):
        return await BOT.deny(update)
    BOT.touch_user(update)
    msg = update.message
    BOT.PENDING.pop(msg.chat_id, None)
    await _run_on_photo(update, context, msg, msg.photo[-1].file_id, (msg.caption or "").strip())


async def cmd_photoquiz(update, context) -> None:
    if not BOT.allowed(update):
        return await BOT.deny(update)
    BOT.touch_user(update)
    msg = update.message
    ref = msg.reply_to_message
    hint = " ".join(context.args or []).strip()
    if ref is not None and getattr(ref, "photo", None):
        await _run_on_photo(update, context, msg, ref.photo[-1].file_id, hint)
        return
    BOT.PENDING[msg.chat_id] = "photoquiz"
    await msg.reply_text("📷 أرسل صورة صفحة الكتاب أو الملزمة الآن وراح أسوي لك امتحاناً منها!")


async def on_button(update, context) -> None:
    query = update.callback_query
    if query is None:
        return
    msg = query.message
    if msg is None or not hasattr(msg, "chat_id") or not BOT.allowed(update):
        await query.answer()
        return
    data = query.data or ""
    chat_id = msg.chat_id

    if data == "pq:last":
        file_id = PHOTO_CACHE.get(chat_id)
        if not file_id:
            await query.answer("انتهت صلاحية الصورة، أرسلها مع كلمة «اختبرني» أو بأمر /photoquiz.", show_alert=True)
            return
        BOT.touch_user(update)
        await query.answer()
        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except Exception:
            pass
        await _run_on_photo(update, context, msg, file_id)
        return

    if data == "pq:stop":
        BATCH_POOL.pop(chat_id, None)
        await query.answer("تم إنهاء الدفعات المتبقية ✅")
        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except Exception:
            pass
        return

    if data == "pq:next":
        if BOT.QUIZ_STATE.get(chat_id):
            await query.answer("أكمل أسئلة الدفعة الحالية أولاً حتى تحفظ درجتك.", show_alert=True)
            return
        pool = BATCH_POOL.get(chat_id)
        if not pool or not pool.get("qs"):
            await query.answer("خلصت كل الأسئلة!", show_alert=True)
            try:
                await query.edit_message_reply_markup(reply_markup=None)
            except Exception:
                pass
            return
        await query.answer()
        nxt = pool["qs"][:BATCH_SIZE]
        pool["qs"] = pool["qs"][BATCH_SIZE:]
        start_num = pool["done"] + 1
        pool["done"] += len(nxt)
        end_num = pool["done"]
        total = pool["total"]

        BOT.QUIZ_STATE[chat_id] = {
            "qs": nxt,
            "i": 0,
            "score": 0,
            "topic": "اختبار من صورة",
        }
        if not pool["qs"]:
            BATCH_POOL.pop(chat_id, None)
            try:
                await query.edit_message_reply_markup(reply_markup=None)
            except Exception:
                pass
            await msg.reply_text(f"🎯 الدفعة الأخيرة ({start_num}–{end_num} من {total}):")
        else:
            rem = len(pool["qs"])
            kb = InlineKeyboardMarkup(
                [[
                    InlineKeyboardButton(
                        f"⏭️ الدفعة التالية ({min(BATCH_SIZE, rem)} أسئلة)",
                        callback_data="pq:next",
                    ),
                    InlineKeyboardButton("🛑 إنهاء", callback_data="pq:stop"),
                ]]
            )
            try:
                await query.edit_message_text(
                    f"🎯 الدفعة الحالية ({start_num}–{end_num} من {total}) — المتبقي {rem} سؤالاً:",
                    reply_markup=kb,
                )
            except Exception:
                pass
        await BOT.send_quiz_question(context, chat_id, BOT.QUIZ_STATE[chat_id])
        return

    await query.answer()


def register(app, bot_module) -> None:
    """Register BEFORE on_callback and BEFORE MessageHandler(filters.PHOTO, on_photo)."""
    global BOT
    BOT = bot_module
    app.add_handler(CallbackQueryHandler(on_button, pattern=r"^pq:"))
    app.add_handler(CommandHandler("photoquiz", cmd_photoquiz))
    app.addHandler(CommandHandler("pq", cmd_photoquiz))
    app.add_handler(MessageHandler(filters.PHOTO & _QuizPhotoFilter(), on_photo_quiz))

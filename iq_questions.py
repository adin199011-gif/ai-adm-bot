"""Iraqi-style exam questions (/iq, /qtypes) for AI ADM."""
from __future__ import annotations

import logging
import re

from telegram.ext import CommandHandler

log = logging.getLogger("ai-adm")

BOT = None

IQ_PROMPT_AR = (
    "اعمل من الموضوع أو النص التالي 6 إلى 8 أسئلة امتحانية متنوعة على الطريقة العراقية، "
    "باللغة العربية وبلا أي مقدمات أو تحيات:\n"
    "نوّع بين الأشكال الخمسة التالية:\n"
    "- علّل (اذكر السبب)\n"
    "- عدّد\n"
    "- قارن بين\n"
    "- أكمل الفراغ (استخدم _ للفراغ)\n"
    "- صح أم خطأ (مع تصحيح الخطأ إن وُجد)\n\n"
    "اتبع هذا التنسيق بالضبط:\n"
    "أسئلة المراجعة:\n"
    "1. علّل: ...\n"
    "2. عدّد: ...\n"
    "3. قارن بين: ...\n"
    "4. أكمل الفراغ: ...\n"
    "5. صح أم خطأ: ...\n"
    "(ويمكن إضافة أسئلة أخرى من نفس الأنواع حتى 6 إلى 8 أسئلة)\n\n"
    "الإجابات النموذجية:\n"
    "1. إجابة مختصرة وواضحة\n"
    "2. إجابة مختصرة وواضحة\n"
    "...\n\n"
    "قواعد صارمة:\n"
    "- لا تكتب أي أسئلة اختيار من متعدد (MCQ).\n"
    "- لا تستخدم أي رموز تنسيق مثل ** أو * أو # أو `.\n"
    "- قواعد الدقة: لا تخترع أرقاماً أو مواد قانونية أو أسماء أدوية أو جرعات غير مؤكدة؛ "
    "وإذا اعتمدت على نص مرفق فالتزم به.\n\n"
    "الموضوع أو النص:\n\n"
)

IQ_PROMPT_EN = (
    "Create 6 to 8 varied exam questions on the following topic/text in English, "
    "with no intro or greeting, covering all 5 types:\n"
    "- Explain why\n"
    "- List / Enumerate\n"
    "- Compare\n"
    "- Fill in the blank (use _ for the blank)\n"
    "- True or False (with brief correction if false)\n\n"
    "Follow this exact format:\n"
    "Review Questions:\n"
    "1. Explain why: ...\n"
    "2. List: ...\n"
    "3. Compare: ...\n"
    "4. Fill in the blank: ...\n"
    "5. True or False: ...\n\n"
    "Model Answers:\n"
    "1. Short concise answer\n"
    "2. Short concise answer\n"
    "...\n\n"
    "Strict rules:\n"
    "- Do NOT include multiple-choice (MCQ) questions.\n"
    "- Do NOT use any markdown formatting like **, *, #, or `.\n"
    "- Accuracy: never invent numbers, legal articles, drug names, or doses.\n\n"
    "Topic or text:\n\n"
)


def _clean_plain(text: str) -> str:
    lines = []
    for raw in (text or "").splitlines():
        ln = raw.replace("**", "").replace("__", "").replace("`", "")
        ln = re.sub(r"^\s*#+\s*", "", ln)
        ln = re.sub(r"^(\s*)[*\-]\s+", r"\1• ", ln)
        lines.append(ln.rstrip())
    return "\n".join(lines).strip()


async def cmd_iq(update, context) -> None:
    if not BOT.allowed(update):
        return await BOT.deny(update)
    BOT.touch_user(update)
    msg = update.message
    topic = " ".join(context.args or []).strip()
    if not topic and msg.reply_to_message:
        topic = (
            msg.reply_to_message.text or msg.reply_to_message.caption or ""
        ).strip()
    if not topic:
        await msg.reply_text(
            "📝 اكتب الموضوع بعد الأمر أو رُد على شرح، مثال:\n"
            "/iq الكيمياء العضوية\n"
            "أو /qtypes التداخلات الدوائية\n"
            "أو رُد على أي رسالة شرح بـ /iq"
        )
        return

    await BOT.typing(context, msg.chat_id)
    is_ar = bool(BOT.ARABIC_RE.search(topic))
    prompt = (IQ_PROMPT_AR if is_ar else IQ_PROMPT_EN) + topic[: min(BOT.MAX_TEXT_CHARS, 12000)]

    try:
        raw = await BOT.gemini_generate(
            [{"role": "user", "parts": [{"text": prompt}]}],
            max_tokens=3000,
            chat_id=msg.chat_id,
        )
    except Exception as e:
        BOT.record_error("iq", str(e))
        await msg.reply_text(f"ما كدرت أعمل الأسئلة: {e}")
        return

    out = _clean_plain(raw)
    if not out:
        await msg.reply_text("ما طلع ناتج واضح، وضّح الموضوع أكثر وجرب مرة ثانية.")
        return

    BOT.add_history(msg.chat_id, "user", "/iq " + topic[:200])
    BOT.add_history(msg.chat_id, "model", out[:2000])
    try:
        BOT.add_topic("iq", topic[:120])
        BOT.bump_usage(update.effective_user.id, "iq")
    except Exception:
        pass

    await BOT._reply_chunks(msg, out[:4000])


def register(app, bot_module) -> None:
    """Register /iq and /qtypes command handlers."""
    global BOT
    BOT = bot_module
    app.add_handler(CommandHandler("iq", cmd_iq))
    app.add_handler(CommandHandler("qtypes", cmd_iq))

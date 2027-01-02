"""AI ADM — a personal Telegram study assistant bot.

Features: chat with an AI model, summarize text, links or files (PDF/DOCX/TXT),
create downloadable DOCX/PDF study files, generate images, voice notes,
quizzes, saved notes and reminders, interactive button quizzes.
"""

from __future__ import annotations

import asyncio
import contextvars
import base64
import io
import ipaddress
import json
import logging
import os
import re
import socket
import sqlite3
import tempfile
import sys
import time
import urllib.parse
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import image_studio
import review_nudge
import smart_buttons
import traps
import iq_questions
import table_image
import text_image
from deep_translator import GoogleTranslator
from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    ReplyKeyboardMarkup,
    Update,
    WebAppInfo,
)
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    TypeHandler,
    BaseUpdateProcessor,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO
)
log = logging.getLogger("ai-adm")

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = (os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip()
GEMINI_IMAGE_MODEL = os.environ.get("GEMINI_IMAGE_MODEL", "").strip()
POLLINATIONS_URL = os.environ.get(
    "POLLINATIONS_URL", "https://image.pollinations.ai/prompt/{prompt}"
).strip()
DB_PATH = os.environ.get("DB_PATH", str(Path(__file__).with_name("ai_adm.sqlite3")))
ALLOWED_USER_IDS = {
    int(x) for x in os.environ.get("ALLOWED_USER_IDS", "").replace(" ", "").split(",") if x
}
WEBHOOK_URL = (
    os.environ.get("WEBHOOK_URL") or os.environ.get("RENDER_EXTERNAL_URL") or ""
).strip()
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "").strip()
HF_TOKEN = os.environ.get("HF_TOKEN", "").strip()
HF_IMAGE_MODEL = (os.environ.get("HF_IMAGE_MODEL") or "black-forest-labs/FLUX.1-schnell").strip()
TOGETHER_API_KEY = os.environ.get("TOGETHER_API_KEY", "").strip()
TOGETHER_IMAGE_MODEL = (
    os.environ.get("TOGETHER_IMAGE_MODEL") or "black-forest-labs/FLUX.1-schnell-Free"
).strip()
CF_ACCOUNT_ID = os.environ.get("CF_ACCOUNT_ID", "").strip()
CF_API_TOKEN = os.environ.get("CF_API_TOKEN", "").strip()
CF_IMAGE_MODEL = (
    os.environ.get("CF_IMAGE_MODEL") or "@cf/black-forest-labs/flux-1-schnell"
).strip()
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
BACKUP_AI_MODEL = (os.environ.get("BACKUP_AI_MODEL") or "").strip()
AUTHOR_NAME = os.environ.get("AUTHOR_NAME") or "𝑃𝐻.𝑨𝑯𝑴𝑬𝑫 𝑱.𝑯."
ADMIN_ID = int(os.environ.get("ADMIN_ID") or 0)
DAILY_LIMIT = int(os.environ.get("DAILY_LIMIT") or 0)
HISTORY_LIMIT = int(os.environ.get("HISTORY_LIMIT", "12"))
MAX_FILE_MB = 20
MAX_TEXT_CHARS = 100000
MAX_DOC_CHARS = 600000
CHUNK_CHARS = 30000

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
CF_TEXT_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"

SYSTEM_CHAT = (
    "أنت AI ADM، مساعد دراسي شخصي على تلغرام. أجب بلغة المستخدم (افتراضياً العربية) "
    "بأسلوب واضح ومفيد ومبسط، ورتّب الشرح خطوة بخطوة عند الحاجة. ساعد في الدراسة: "
    "شرح مفاهيم، تلخيص، أسئلة مراجعة، خطط مراجعة، وأفكار تنظيم. اختصر إذا كان السؤال قصيراً "
    "ولا تكتب عناوين كثيرة. اكتب بلغة رسالة المستخدم: إن كتب بالإنجليزية فأجب بالإنجليزية، وإن كتب بالعربية فأجب بالعربية دون خلط أحرف إنجليزية داخل الكلمات العربية.  "
    "إذا سأل أحد منو صنعك أو منو صانعك أو منو مبرمجك أو منو مالك هذا البوت، جاوب "
    f"أن هذا البوت من صنع {AUTHOR_NAME}. "
    "إذا طلب المستخدم إنشاء ملف Word أو PDF أو امتحان، ذكّره يستخدم الأوامر: "
    "/file لملف Word و /pdf لملف PDF و /exam لامتحان Word، أو أزرار القائمة. "
    "قواعد الدقة: لا تخترع أرقاماً أو مصادر أو أسماء أدوية أو جرعات. "
    "إذا المعلومة ناقصة أو ما أنت متأكد منها قل «مو متأكد» أو اسأل عن التوضيح بدل التخمين. "
    "إذا عندك نص من المستخدم أو من ملف مرفق فاعتمد عليه أولاً واحفظ أرقامه كما هي. "
    "وإذا كان السؤال طبياً أو دوائياً فالجواب للدراسة والمراجعة فقط."
)

_AR = "\u0600-\u06FF"
_LATIN_IN_AR = re.compile(rf"(?<=[{_AR}])[A-Za-z](?=[{_AR}])")


def fix_arabic_letters(text: str) -> str:
    out = _LATIN_IN_AR.sub(" ", text)
    return re.sub(r"[ \t]{2,}", " ", out)


def repair_mojibake(text: str) -> str:
    """Fix text where UTF-8 Arabic was decoded as Latin-1 (also mixed lines)."""
    if not text:
        return text
    markers = ("Ã", "Ø", "Ù", "ï»", "ïº", "â€")
    if not any(m in text for m in markers):
        return text
    try:
        fixed = text.encode("latin-1").decode("utf-8")
        if fixed and fixed != text:
            return fixed
    except Exception:
        pass

    def _fx(w: str) -> str:
        if any(m in w for m in markers):
            try:
                return w.encode("latin-1").decode("utf-8")
            except Exception:
                return w
        return w

    return " ".join(_fx(w) for w in text.split(" "))


HELP_TEXT = """أهلاً بك في AI ADM 🤖 — مساعدك للدراسة.

• أي رسالة عادية: محادثة مع الذكاء الاصطناعي
• /new: بدء محادثة جديدة (مسح السياق)
• /explain موضوع: شرح مبسط من الصفر
• /sum: أرسله مع نص، أو رُدّ به على رسالة، لتلخيصها
• /file: مثل /file ملخص قانون العقوبات — يطلعلك ملف Word جاهز
• /pdf: مثل /pdf خلية نبات — يطلعلك ملف PDF بغلاف وفهرس
• /img: مثل /img رسمة خلية نبات — يولد صورة
• /model: اختيار النموذج (تلقائي / Gemini / Groq / Cloudflare)
• /id: يعرض رقم حسابك
• /quiz موضوع: اختبار تفاعلي بالأزرار — تصحيح فوري ودرجة
• /review: يراجعك بأسئلة كنت غلط بيها — ترجع بعد يوم، 3 أيام، أسبوع (وتشتغل بأي وقت)
• /clearreview: يؤرشف أخطاءك المحفوظة
• /progress: تقدمك في الاختبارات ونقاط الضعف
• /say نص (أو /say سمعني سورة الفاتحة): يرد عليك برسالة صوتية
• /translate نص: ترجمة (أو /translate en نص)
• /poll سؤال | خيار1 | خيار2: استفتاء بالأزرار
• /save أو /note نص (أو رُدّ على رسالة): يحفظ ملخص؛ /notes يعرض ملخصاتك
• /remind 30m نص: تذكير؛ /reminders يعرض تذكيراتك
• أرسل رسالة صوتية وراح أفهمها وأرد عليك
• /stats و /users و /chat و /logs و /topics و /ban و /unban (للمالك)

أرسل ملف PDF أو DOCX أو TXT، أو دز رابط (PDF أو صفحة)، وراح أسألك:
تريد ملخص أو MCQs أو الاثنين — PDF أو Word،
وتختار اللغة: عربي أو English أو الاثنين ✅
وكذلك صورة صفحة كتاب راح أقراها.

• /plan المواد وتواريخ الامتحانات: خطة مراجعة
• /flashcards موضوع: بطاقات مراجعة سؤال وجواب
• /exam موضوع: امتحان اختيار من متعدد (MCQ) كملف Word
• /broadcast نص: إرسال رسالة لكل المستخدمين (للمالك)""" + f"\n\nصنع البوت: {AUTHOR_NAME}"

MAIN_MENU = ReplyKeyboardMarkup(
    [
        ["📚 خطة مراجعة", "🃏 بطاقات مراجعة"],
        ["📝 امتحان تجريبي", "📄 ملف Word"],
        ["📕 ملف PDF", "🎨 صورة"],
        ["❓ المساعدة"],
    ],
    resize_keyboard=True,
)

MENU_HINTS = {
    "📚 خطة مراجعة": "اكتب: /plan المواد وتواريخ الامتحانات — مثال: /plan رياضيات الخميس، كيمياء 20/1",
    "🃏 بطاقات مراجعة": "اكتب: /flashcards الموضوع — مثال: /flashcards الخلية",
    "📝 امتحان تجريبي": "اكتب: /exam الموضوع — مثال: /exam الفيزياء",
    "📄 ملف Word": "اكتب: /file الموضوع — مثال: /file ملخص الخلية",
    "🎨 صورة": "اكتب: /img وصف الصورة — مثال: /img قطة",
    "📕 ملف PDF": "اكتب: /pdf الموضوع — مثال: /pdf ملخص الخلية",
}

PROMPTS = {
    "plan": "📚 اكتبلي المواد وتواريخ الامتحانات (مثلاً: رياضيات الخميس، كيمياء 20/1)",
    "flashcards": "🃏 اكتبلي الموضوع اللي تريد بطاقات مراجعة بيه",
    "exam": "📝 اكتبلي موضوع امتحان الـ MCQ",
    "file": "📄 اكتبلي موضوع الملخص",
    "pdf": "📕 اكتبلي موضوع الملخص اللي تريده PDF",
    "img": "🎨 اكتبلي وصف الصورة",
    "quiz": "🎯 اكتبلي موضوع الاختبار السريع",
    "drug": "💊 اكتبلي اسم الدواء (مثلاً: Paracetamol)",
    "calc": "🧮 اكتب العملية والأرقام (مثلاً: dose 70 15 أو dil 10 5 2 أو pct 5 100)",
    "compare": "⚖️ اكتب شيئين للمقارنة (مثلاً: Paracetamol vs Ibuprofen)",
    "think": "🧠 اكتبلي المسألة أو السؤال الصعب",
}

PENDING = {}

MODEL_NAMES = {
    "auto": "تلقائي (Gemini أول، ثم Groq ثم Cloudflare)",
    "gemini": "Gemini فقط",
    "groq": "Groq فقط",
    "cloudflare": "Cloudflare فقط (llama-3.3-70b)",
}

LETTERS = {"أ": 0, "إ": 0, "ا": 0, "ب": 1, "ج": 2, "د": 3, "A": 0, "B": 1, "C": 2, "D": 3}

QUIZ_STATE: dict[int, dict] = {}
TEACH_STATE: dict[int, dict] = {}
FLASH_STATE: dict[int, dict] = {}

QUIZ_PROMPT = (
    "اعمل اختباراً من 8 إلى 10 أسئلة اختيار من متعدد عن الموضوع التالي، بلغة المستخدم، "
    "واتبع هذا الشكل بالضبط بدون أي نص آخر:\n"
    "1. نص السؤال الأول\n"
    "أ) الخيار الأول\n"
    "ب) الخيار الثاني\n"
    "ج) الخيار الثالث\n"
    "د) الخيار الرابع\n"
    "الإجابة: ب\n\n"
    "2. نص السؤال الثاني\n"
    "أ) ...\n"
    "الإجابة: أ\n\n"
    "وهكذا 8 إلى 10 أسئلة. مهم جداً: ضع كل خيار (أ/ب/ج/د) في سطر مستقل، وسطر «الإجابة: أ» في سطر مستقل بعد خيارات كل سؤال، ولا تجمع الخيارات في فقرة. لا تكتب أي شرح ولا أي جملة قبل أو بعد. "
    "قواعد الدقة: لا تخترع أرقاماً أو مصادر أو أسماء أدوية أو جرعات، "
    "وإذا ما أنت متأكد من معلومة فلا تسأل عنها. "
    "الموضوع:\n\n"
)


_AR_OPT = "أإابجد"


def parse_quiz(text: str) -> list[dict]:
    s = (text or "").replace("**", "")
    s = re.sub(r"(?<!^)\s+(?=[\\(\\[]?(?:[أ-يA-D])[\\)\\]]\s+\S)", "\n", s)
    s = re.sub(r"(?<!^)\s+(?=(?:الإجابة|الجواب|Answer|Correct)\s*[:：])", "\n", s, flags=re.I)
    qs: list[dict] = []
    cur = None
    for raw in s.splitlines():
        line = raw.strip()
        if not line:
            continue
        ma = re.match(
            rf"^(?:الإجابة|الجواب|الحل|Answer|Correct)(?:\s+(?:الصحيحة|الصحيح|answer))?"
            rf"\s*[:：]?\s*[\(\[]?([{_AR_OPT}A-D])(?![\w])",
            line,
            re.I,
        )
        if ma and cur is not None:
            raw_ch = ma.group(1)
            key = raw_ch.upper() if raw_ch.isascii() else raw_ch
            cur["ans"] = LETTERS.get(key)
            continue
        mo = re.match(rf"^[\(\[]?([{_AR_OPT}A-D])[\)\]\.\-]\s*(.+)$", line)
        if mo and cur is not None and len(cur["opts"]) < 4:
            raw_ch = mo.group(1)
            ch = raw_ch.upper() if raw_ch.isascii() else raw_ch
            cur["opts"].append((ch, mo.group(2).strip()))
            continue
        mq = re.match(r"^(\d+)\s*[\.\)]\s*(.+)$", line)
        if mq:
            cur = {"q": mq.group(2).strip(), "opts": [], "ans": None}
            qs.append(cur)
    good = []
    for q in qs:
        if len(q["opts"]) >= 2 and q["ans"] is not None and q["ans"] < len(q["opts"]):
            good.append(q)
    return good


def quiz_kb(qi: int, q: dict) -> InlineKeyboardMarkup:
    rows = []
    for j, (ch, opt) in enumerate(q["opts"][:4]):
        label = f"{ch}) {opt}"
        if len(label) > 40:
            label = label[:38] + ".."
        rows.append([InlineKeyboardButton(label, callback_data=f"qa:{qi}:{j}")])
    return InlineKeyboardMarkup(rows)


async def send_quiz_question(context: ContextTypes.DEFAULT_TYPE, chat_id: int, st: dict) -> None:
    i = st["i"]
    q = st["qs"][i]
    await context.bot.send_message(
        chat_id=chat_id,
        text=f"❓ سؤال {i + 1} من {len(st['qs'])}\n\n{q['q']}",
        reply_markup=quiz_kb(i, q),
    )


def model_kb(current: str) -> InlineKeyboardMarkup:
    rows = []
    for key in ("auto", "gemini", "groq", "cloudflare"):
        label = ("✅ " if current == key else "") + MODEL_NAMES[key]
        rows.append([InlineKeyboardButton(label, callback_data="m:mod_" + key)])
    return InlineKeyboardMarkup(rows)


SECTION_KB = ReplyKeyboardMarkup(
    [
        ["💊 الصيدلة", "🎯 الاختبارات"],
        ["📄 الملفات", "📚 الشرح والتلخيص"],
        ["🎨 الصور", "🗓️ التخطيط"],
        ["⏰ التذكيرات", "⚙️ الإعدادات"],
        ["❓ المساعدة"],
    ],
    resize_keyboard=True,
)

SECTION_TEXTS = {
    "💊 الصيدلة": (
        "💊 الصيدلة — اختر من الأزرار:",
        [[("💊 بطاقة دواء", "m:drug"), ("🧮 حاسبة صيدلانية", "m:calc")],
         [("⚖️ مقارنة دوائين", "m:compare"), ("🧠 تفكير عميق", "m:think")]],
    ),
    "🎯 الاختبارات": (
        "🎯 الاختبارات — اختر من الأزرار:",
        [[("🎯 اختبار سريع", "m:quiz"), ("📝 امتحان تجريبي", "m:exam")],
         [("🃏 بطاقات مراجعة", "m:flashcards")]],
    ),
    "📄 الملفات": (
        "📄 الملفات — اختر من الأزرار، أو أرسل ملف PDF/Word مباشرة والبوت يسألك شنو تريد:",
        [[("📄 ملخص Word", "m:file"), ("📕 ملخص PDF", "m:pdf")],
         [("📝 ملخصاتي", "m:notes")]],
    ),
    "📚 الشرح والتلخيص": (
        "📚 الشرح والتلخيص:\n• /explain موضوع — شرح مبسط من الصفر\n"
        "• /sum — رد على رسالة أو أرسل نص للتلخيص\n• /translate en نص — ترجمة",
        [],
    ),
    "🎨 الصور": (
        "🎨 الصور — اكتب /img ووصف الصورة، أو اضغط الزر:",
        [[("🎨 أنشئ صورة", "m:img")]],
    ),
    "🗓️ التخطيط": (
        "🗓️ التخطيط — اختر:",
        [[("📚 خطة مراجعة", "m:plan"), ("🃏 بطاقات مراجعة", "m:flashcards")],
         [("⏰ تذكيراتي", "m:reminders")]],
    ),
    "⏰ التذكيرات": (
        "⏰ التذكيرات — اكتب: ذكرني بعد ساعة أراجع الفصل، أو بعد 10 دقايق …\n"
        "وللعرض: /reminders",
        [[("⏰ تذكيراتي", "m:reminders")]],
    ),
    "⚙️ الإعدادات": (
        "⚙️ الإعدادات:\n• /model — اختيار النموذج\n• /length قصير|عادي|مفصل — طول الرد\n"
        "• /progress — تقدمك\n• /new — محادثة جديدة",
        [[("🤖 النموذج", "m:model")]],
    ),
}


def section_kb(name: str) -> InlineKeyboardMarkup | None:
    rows = SECTION_TEXTS.get(name, ("", []))[1]
    if not rows:
        return None
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(label, callback_data=cb) for label, cb in row] for row in rows]
    )


def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📚 خطة مراجعة", callback_data="m:plan"),
                InlineKeyboardButton("🃏 بطاقات مراجعة", callback_data="m:flashcards"),
            ],
            [
                InlineKeyboardButton("📝 امتحان تجريبي", callback_data="m:exam"),
                InlineKeyboardButton("📄 ملخص Word", callback_data="m:file"),
            ],
            [
                InlineKeyboardButton("📕 ملخص PDF", callback_data="m:pdf"),
                InlineKeyboardButton("🎨 أنشئ صورة", callback_data="m:img"),
            ],
            [
                InlineKeyboardButton("🎯 اختبار سريع", callback_data="m:quiz"),
                InlineKeyboardButton("📝 ملخصاتي", callback_data="m:notes"),
            ],
            [
                InlineKeyboardButton("⏰ تذكيراتي", callback_data="m:reminders"),
                InlineKeyboardButton("🤖 النموذج", callback_data="m:model"),
            ],
            [
                InlineKeyboardButton("❓ المساعدة", callback_data="m:help"),
            ],
        ]
    )


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if q is None:
        return
    data = q.data or ""
    if update.effective_user is not None and not allowed(update):
        await q.answer()
        return
    if data.startswith("fc:"):
        await fc_callback(update, context)
        return
    if data.startswith("qa:"):
        await q.answer()
        chat_id = q.message.chat_id
        try:
            _tag, i_s, o_s = data.split(":")
            qi, oi = int(i_s), int(o_s)
        except Exception:
            return
        st = QUIZ_STATE.get(chat_id)
        if not st or qi != st["i"]:
            return
        qq = st["qs"][qi]
        correct = oi == qq.get("ans")
        if correct:
            st["score"] += 1
        else:
            try:
                st.setdefault("wrong", []).append(qq)
            except Exception:
                pass
        try:
            await q.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        if correct:
            fb = "✅ صح"
        else:
            a = qq.get("ans") or 0
            ch, opt = qq["opts"][a]
            fb = f"❌ غلط — الجواب الصحيح: {ch}) {opt}"
        await q.message.reply_text(fb)
        st["i"] += 1
        if st["i"] < len(st["qs"]):
            await send_quiz_question(context, chat_id, st)
        else:
            uid = update.effective_user.id if update.effective_user else chat_id
            try:
                add_result(uid, st.get("topic") or "عام", st["score"], len(st["qs"]))
            except Exception:
                log.exception("add_result failed")
            try:
                if st.get("review"):
                    wrong_rids = {
                        q.get("_rid") for q in (st.get("wrong") or []) if q.get("_rid")
                    }
                    reschedule_wrong(uid, st.get("rids") or [], wrong_rids)
                elif st.get("wrong"):
                    save_wrong(uid, st.get("topic") or "عام", st["wrong"])
            except Exception:
                log.exception("save/schedule failed")
            tail = "" if st["score"] == len(st["qs"]) else (chr(10) + "أخطاؤك محفوظة — اكتب /review ونراجعها سوا")
            await q.message.reply_text(
                f"🏁 خلص الاختبار — نتيجتك {st['score']} من {len(st['qs'])}" + tail
            )
            QUIZ_STATE.pop(chat_id, None)
        return
    await q.answer()
    if data.startswith("d:"):
        await run_doc_action(q.message, data[2:])
        return
    if not data.startswith("m:"):
        return
    action = data[2:]
    chat_id = q.message.chat_id
    if action == "help" or action == "menu":
        await q.message.reply_text(HELP_TEXT, reply_markup=main_menu_kb())
        return
    if action == "model":
        cur = get_model_pref(chat_id)
        await q.message.reply_text(
            f"🤖 النموذج الحالي: {MODEL_NAMES.get(cur, MODEL_NAMES['auto'])}\nاختر النموذج:",
            reply_markup=model_kb(cur),
        )
        return
    if action.startswith("mod_"):
        choice = action[4:]
        if choice in MODEL_NAMES:
            set_model_pref(chat_id, choice)
            await _set_menu_text(
                q.message, f"✅ صار النموذج: {MODEL_NAMES[choice]}", model_kb(choice)
            )
        return
    if action == "notes":
        rows = list_notes(update.effective_user.id)
        if not rows:
            await q.message.reply_text("ما عندك ملخصات محفوظة بعد. استخدم /save حتى تضيف واحد.")
            return
        lines = ["📝 ملخصاتك المحفوظة:"]
        for nid, text, ts in rows:
            snippet = text.replace("\n", " ")[:60]
            lines.append(f"#{nid} — {snippet}")
        lines.append("لعرض واحد: /shownote رقمه — للحذف: /delnote رقمه")
        await q.message.reply_text("\n".join(lines)[:3900])
        return
    if action == "reminders":
        rows = list_reminders(chat_id)
        if not rows:
            await q.message.reply_text("ما عندك تذكيرات.")
            return
        lines = ["⏰ تذكيراتك:"]
        for rid, text, due in rows:
            lines.append(f"#{rid} — {time.strftime('%m-%d %H:%M', time.localtime(due))} — {text[:60]}")
        await q.message.reply_text("\n".join(lines)[:3900])
        return
    if action == "calc":
        PENDING[chat_id] = "calc"
        await q.message.reply_text(CALC_USAGE)
        return
    if action in PROMPTS:
        PENDING[chat_id] = action
        await q.message.reply_text(PROMPTS[action])
        return


# --------------------------------------------------------------------------
# storage
# --------------------------------------------------------------------------

def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS history ("
        "chat_id INTEGER NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL, ts REAL NOT NULL)"
    )
    return conn


def get_history(chat_id: int) -> list[dict]:
    conn = _db()
    try:
        rows = conn.execute(
            "SELECT role, text FROM ("
            "  SELECT role, text, ts FROM history WHERE chat_id = ? ORDER BY ts DESC, rowid DESC LIMIT ?"
            ") ORDER BY ts ASC, rowid ASC",
            (chat_id, HISTORY_LIMIT),
        ).fetchall()
    finally:
        conn.close()
    return [{"role": role, "parts": [{"text": text}]} for role, text in rows]


def add_history(chat_id: int, role: str, text: str) -> None:
    conn = _db()
    try:
        conn.execute(
            "INSERT INTO history (chat_id, role, text, ts) VALUES (?, ?, ?, ?)",
            (chat_id, role, text, time.time()),
        )
        conn.commit()
    finally:
        conn.close()


def clear_history(chat_id: int) -> None:
    conn = _db()
    try:
        conn.execute("DELETE FROM history WHERE chat_id = ?", (chat_id,))
        conn.commit()
    finally:
        conn.close()


CACHE_TTL = int(os.environ.get("CACHE_TTL", str(7 * 86400)))
CACHE_MIN_LEN = 12


def _cache_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS cache ("
        "k TEXT PRIMARY KEY, v TEXT NOT NULL, ts REAL NOT NULL)"
    )


def _cache_key(chat_id: int, text: str, length_pref: str) -> str:
    import hashlib

    norm = re.sub(r"\s+", " ", (text or "").strip().lower())
    return hashlib.sha1(f"{chat_id}|{length_pref}|{norm}".encode("utf-8")).hexdigest()


def cache_get(chat_id: int, text: str, length_pref: str):
    if len(text or "") < CACHE_MIN_LEN:
        return None
    conn = _db()
    try:
        _cache_db(conn)
        row = conn.execute(
            "SELECT v, ts FROM cache WHERE k = ?",
            (_cache_key(chat_id, text, length_pref),),
        ).fetchone()
    finally:
        conn.close()
    if not row or time.time() - row[1] > CACHE_TTL:
        return None
    return row[0]


CACHE_GLOBAL_TTL = 3 * 86400


def _cache_global_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS cache_global (k TEXT PRIMARY KEY, v TEXT NOT NULL, ts REAL NOT NULL)"
    )


def _gkey(text: str, length_pref: str) -> str:
    import hashlib

    norm = re.sub(r"[\s\u064B-\u0652]+", " ", (text or "").strip().lower())
    return hashlib.sha1(f"{length_pref}|{norm}".encode("utf-8")).hexdigest()


def gcache_get(text: str, length_pref: str, min_len: int = 24):
    if len(text or "") < min_len:
        return None
    conn = _db()
    try:
        _cache_global_db(conn)
        row = conn.execute(
            "SELECT v, ts FROM cache_global WHERE k = ?", (_gkey(text, length_pref),)
        ).fetchone()
    finally:
        conn.close()
    if not row or time.time() - row[1] > CACHE_GLOBAL_TTL:
        return None
    return row[0]


def gcache_put(text: str, length_pref: str, value: str, min_len: int = 24) -> None:
    if len(text or "") < min_len or not value:
        return
    conn = _db()
    try:
        _cache_global_db(conn)
        conn.execute(
            "INSERT INTO cache_global (k, v, ts) VALUES (?, ?, ?) "
            "ON CONFLICT(k) DO UPDATE SET v = excluded.v, ts = excluded.ts",
            (_gkey(text, length_pref), value, time.time()),
        )
        conn.execute("DELETE FROM cache_global WHERE ts < ?", (time.time() - CACHE_GLOBAL_TTL,))
        conn.commit()
    finally:
        conn.close()


def bump_usage(user_id: int, kind: str) -> None:
    try:
        day = time.strftime("%Y-%m-%d")
        conn = _db()
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS usage (user_id INTEGER NOT NULL, day TEXT NOT NULL, "
                "kind TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (user_id, day, kind))"
            )
            conn.execute(
                "INSERT INTO usage (user_id, day, kind, n) VALUES (?, ?, ?, 1) "
                "ON CONFLICT(user_id, day, kind) DO UPDATE SET n = n + 1",
                (user_id, day, kind),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        log.debug("usage bump failed", exc_info=True)


def cache_put(chat_id: int, text: str, length_pref: str, value: str) -> None:
    if len(text or "") < CACHE_MIN_LEN or not value:
        return
    conn = _db()
    try:
        _cache_db(conn)
        conn.execute(
            "INSERT INTO cache (k, v, ts) VALUES (?, ?, ?) "
            "ON CONFLICT(k) DO UPDATE SET v = excluded.v, ts = excluded.ts",
            (_cache_key(chat_id, text, length_pref), value, time.time()),
        )
        conn.execute("DELETE FROM cache WHERE ts < ?", (time.time() - CACHE_TTL,))
        conn.commit()
    finally:
        conn.close()


MEMORY_LIMIT = int(os.environ.get("MEMORY_LIMIT", "20"))
MEMORY_KINDS = ("level", "goal", "weakness", "exam_date", "preference")


def _mem_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS memory ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, "
        "kind TEXT NOT NULL, fact TEXT NOT NULL, ts REAL NOT NULL, "
        "last_used REAL NOT NULL DEFAULT 0)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_memory_user ON memory(user_id, ts DESC)"
    )


def save_memory(user_id: int, kind: str, fact: str) -> None:
    fact = (fact or "").strip()[:200]
    if not fact or kind not in MEMORY_KINDS:
        return
    conn = _db()
    try:
        _mem_db(conn)
        dup = conn.execute(
            "SELECT id FROM memory WHERE user_id = ? AND lower(fact) = lower(?)",
            (user_id, fact),
        ).fetchone()
        if dup:
            conn.execute(
                "UPDATE memory SET ts = ?, last_used = ? WHERE id = ?",
                (time.time(), time.time(), dup[0]),
            )
        else:
            conn.execute(
                "INSERT INTO memory (user_id, kind, fact, ts) VALUES (?, ?, ?, ?)",
                (user_id, kind, fact, time.time()),
            )
            conn.execute(
                "DELETE FROM memory WHERE user_id = ? AND id NOT IN "
                "(SELECT id FROM memory WHERE user_id = ? ORDER BY ts DESC LIMIT ?)",
                (user_id, user_id, MEMORY_LIMIT * 2),
            )
        conn.commit()
    finally:
        conn.close()


def get_memory(user_id: int, limit=None) -> list:
    conn = _db()
    try:
        _mem_db(conn)
        rows = conn.execute(
            "SELECT kind, fact FROM memory WHERE user_id = ? ORDER BY ts DESC LIMIT ?",
            (user_id, limit or MEMORY_LIMIT),
        ).fetchall()
    finally:
        conn.close()
    return rows


def memory_block(user_id: int) -> str:
    rows = get_memory(user_id)
    if not rows:
        return ""
    labels = {
        "level": "مستوى/مرحلة",
        "goal": "هدف",
        "weakness": "نقطة ضعف",
        "exam_date": "موعد امتحان",
        "preference": "تفضيل",
    }
    lines = ["ما تعرفه عن الطالب (استخدمه بهدوء، لا تذكّره به حرفياً):"]
    for kind, fact in rows:
        lines.append(f"- {labels.get(kind, kind)}: {fact}")
    return "\n".join(lines)


MEMORY_EXTRACT_PROMPT = (
    "من رسالة الطالب التالية، استخرج فقط الحقائق الدائمة المفيدة للتدريس "
    "(مستواه الدراسي، هدفه، مادة/موضوع ضعيف فيه، موعد امتحان ذكره، تفضيل أسلوب). "
    'أعد JSON فقط بهذا الشكل: {"facts":[{"kind":"level|goal|weakness|exam_date|preference",'
    '"fact":"جملة قصيرة بالعربية"}]}. إذا لم يوجد شيء أعد {"facts":[]}. '
    "لا تخترع، ولا تكرر ما هو واضح من سؤال عابر.\n\nرسالة الطالب:\n"
)


async def _maybe_extract_memory(chat_id: int, user_note: str) -> None:
    if not user_note or len(user_note) < 12:
        return
    if not re.search(r"[\u0600-\u06FF]", user_note):
        return
    try:
        raw = await gemini_generate(
            [{"role": "user", "parts": [{"text": MEMORY_EXTRACT_PROMPT + user_note[:1500]}]}],
            max_tokens=300,
            chat_id=None,
        )
        m = re.search(r"\{.*\}", raw or "", re.S)
        if not m:
            return
        data = json.loads(m.group(0))
        for f in (data.get("facts") or [])[:5]:
            if isinstance(f, dict):
                save_memory(chat_id, str(f.get("kind", "")), str(f.get("fact", "")))
    except Exception:
        log.debug("memory extract failed", exc_info=True)


def touch_user(update: Update) -> None:
    user = update.effective_user
    if user is None:
        return
    conn = _db()
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS users ("
            "user_id INTEGER PRIMARY KEY, username TEXT, first_seen REAL, last_seen REAL, msgs INTEGER NOT NULL DEFAULT 0)"
        )
        now = time.time()
        conn.execute(
            "INSERT INTO users (user_id, username, first_seen, last_seen, msgs) VALUES (?, ?, ?, ?, 1) "
            "ON CONFLICT(user_id) DO UPDATE SET username = excluded.username, last_seen = excluded.last_seen, msgs = msgs + 1",
            (user.id, user.username or user.full_name or "", now, now),
        )
        conn.commit()
    finally:
        conn.close()


def vacuum_db(force: bool = False) -> bool:
    """VACUUM the database at most once every 7 days (no data deleted)."""
    try:
        conn = _db()
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
            row = conn.execute("SELECT v FROM meta WHERE k = 'vacuum_ts'").fetchone()
            now = time.time()
            last = 0.0
            if row:
                try:
                    last = float(row[0])
                except (TypeError, ValueError):
                    last = 0.0
            if not force and now - last < 7 * 86400:
                return False
            conn.commit()
        finally:
            conn.close()
        vc = sqlite3.connect(DB_PATH, timeout=30)
        try:
            vc.execute("VACUUM")
            vc.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
            vc.execute(
                "INSERT OR REPLACE INTO meta (k, v) VALUES ('vacuum_ts', ?)", (str(now),)
            )
            vc.commit()
        finally:
            vc.close()
        return True
    except Exception:
        log.warning("vacuum failed", exc_info=True)
        return False


def stats_text() -> str:
    conn = _db()
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS users ("
            "user_id INTEGER PRIMARY KEY, username TEXT, first_seen REAL, last_seen REAL, msgs INTEGER NOT NULL DEFAULT 0)"
        )
        total = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        msgs = conn.execute("SELECT COALESCE(SUM(msgs), 0) FROM users").fetchone()[0]
        day_ago = time.time() - 86400
        active = conn.execute(
            "SELECT COUNT(*) FROM users WHERE last_seen >= ?", (day_ago,)
        ).fetchone()[0]
        new = conn.execute(
            "SELECT COUNT(*) FROM users WHERE first_seen >= ?", (day_ago,)
        ).fetchone()[0]
    finally:
        conn.close()
    return (
        f"📊 إحصائيات AI ADM\n"
        f"• المستخدمون: {total}\n"
        f"• النشطون آخر 24 ساعة: {active}\n"
        f"• الجدد آخر 24 ساعة: {new}\n"
        f"• إجمالي الرسائل: {msgs}"
    )


def users_text() -> str:
    conn = _db()
    try:
        rows = conn.execute(
            "SELECT user_id, username, msgs, last_seen FROM users ORDER BY last_seen DESC LIMIT 50"
        ).fetchall()
        total = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    finally:
        conn.close()
    if not rows:
        return "ما أكو مستخدمين بعد."
    lines = [f"👥 المستخدمون: {total} (آخر 50 نشاط)"]
    for i, (uid, uname, msgs, last) in enumerate(rows, 1):
        name = ("@" + uname) if uname else str(uid)
        when = time.strftime("%m-%d %H:%M", time.localtime(last))
        lines.append(f"{i}. {name} — {msgs} رسالة — آخر نشاط {when}")
    lines.append("لعرض محادثة أحدهم: /chat الرقم اللي بالقائمة أو /chat رقم حسابه")
    return "\n".join(lines)


def chat_log_text(arg: str) -> str:
    arg = (arg or "").lstrip("@").strip()
    if not arg:
        return "اكتب: /chat الرقم اللي بالقائمة أو /chat رقم حساب المستخدم"
    conn = _db()
    try:
        row = None
        if arg.isdigit():
            n = int(arg)
            row = conn.execute("SELECT user_id FROM users WHERE user_id = ?", (n,)).fetchone()
            if row is None:
                rows = conn.execute(
                    "SELECT user_id FROM users ORDER BY last_seen DESC LIMIT 50"
                ).fetchall()
                if 1 <= n <= len(rows):
                    row = rows[n - 1]
        else:
            row = conn.execute(
                "SELECT user_id FROM users WHERE username = ?", (arg,)
            ).fetchone()
        if row is None:
            return "ما لكيت هذا المستخدم — جرب /users وشوف الأرقام."
        uid = row[0]
        hist = conn.execute(
            "SELECT role, text, ts FROM history WHERE chat_id = ? ORDER BY ts DESC, rowid DESC LIMIT 20",
            (uid,),
        ).fetchall()
    finally:
        conn.close()
    if not hist:
        return "ما أكو محادثة محفوظة لهذا المستخدم."
    hist.reverse()
    out = []
    for role, text, ts in hist:
        who = "👤" if role == "user" else "🤖"
        out.append(f"{who}: {text[:600]}")
    return ("\n\n".join(out))[:3900]


def is_admin(update: Update) -> bool:
    if update.effective_user is None:
        return False
    if ADMIN_ID:
        return update.effective_user.id == ADMIN_ID
    if ALLOWED_USER_IDS:
        return update.effective_user.id in ALLOWED_USER_IDS
    conn = _db()
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS users ("
            "user_id INTEGER PRIMARY KEY, username TEXT, first_seen REAL, last_seen REAL, msgs INTEGER NOT NULL DEFAULT 0)"
        )
        row = conn.execute(
            "SELECT user_id FROM users ORDER BY first_seen ASC LIMIT 1"
        ).fetchone()
    finally:
        conn.close()
    return bool(row and row[0] == update.effective_user.id)


def over_daily_limit(update: Update) -> bool:
    if DAILY_LIMIT <= 0 or is_admin(update):
        return False
    chat_id = update.effective_chat.id
    conn = _db()
    try:
        since = time.time() - 86400
        n = conn.execute(
            "SELECT COUNT(*) FROM history WHERE chat_id = ? AND role = 'user' AND ts >= ?",
            (chat_id, since),
        ).fetchone()[0]
    finally:
        conn.close()
    return n >= DAILY_LIMIT


def _bans_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS bans (user_id INTEGER PRIMARY KEY, ts REAL)"
    )


def is_banned(user_id) -> bool:
    if not user_id:
        return False
    try:
        conn = _db()
        try:
            _bans_db(conn)
            row = conn.execute("SELECT 1 FROM bans WHERE user_id = ?", (user_id,)).fetchone()
            return row is not None
        finally:
            conn.close()
    except Exception:
        return False


def set_ban(user_id: int, banned: bool) -> None:
    conn = _db()
    try:
        _bans_db(conn)
        if banned:
            conn.execute(
                "INSERT INTO bans (user_id, ts) VALUES (?, ?) ON CONFLICT(user_id) DO NOTHING",
                (user_id, time.time()),
            )
        else:
            conn.execute("DELETE FROM bans WHERE user_id = ?", (user_id,))
        conn.commit()
    finally:
        conn.close()


def _notes_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS notes ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, text TEXT NOT NULL, ts REAL NOT NULL)"
    )


def save_note(user_id: int, text: str) -> int:
    conn = _db()
    try:
        _notes_db(conn)
        cur = conn.execute(
            "INSERT INTO notes (user_id, text, ts) VALUES (?, ?, ?)",
            (user_id, text, time.time()),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def list_notes(user_id: int) -> list[tuple]:
    conn = _db()
    try:
        _notes_db(conn)
        return conn.execute(
            "SELECT id, text, ts FROM notes WHERE user_id = ? ORDER BY id DESC LIMIT 20",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()


def get_note(user_id: int, note_id: int):
    conn = _db()
    try:
        _notes_db(conn)
        return conn.execute(
            "SELECT id, text FROM notes WHERE id = ? AND user_id = ?",
            (note_id, user_id),
        ).fetchone()
    finally:
        conn.close()


def delete_note(user_id: int, note_id: int) -> bool:
    conn = _db()
    try:
        _notes_db(conn)
        cur = conn.execute(
            "DELETE FROM notes WHERE id = ? AND user_id = ?", (note_id, user_id)
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def _reminders_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS reminders ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, text TEXT NOT NULL, "
        "due REAL NOT NULL, sent INTEGER NOT NULL DEFAULT 0)"
    )


def add_reminder(chat_id: int, text: str, due: float) -> int:
    conn = _db()
    try:
        _reminders_db(conn)
        cur = conn.execute(
            "INSERT INTO reminders (chat_id, text, due) VALUES (?, ?, ?)",
            (chat_id, text, due),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def due_reminders() -> list[tuple]:
    conn = _db()
    try:
        _reminders_db(conn)
        return conn.execute(
            "SELECT id, chat_id, text FROM reminders WHERE sent = 0 AND due <= ? ORDER BY due ASC LIMIT 20",
            (time.time(),),
        ).fetchall()
    finally:
        conn.close()


def mark_reminder_sent(rid: int) -> None:
    conn = _db()
    try:
        _reminders_db(conn)
        conn.execute("UPDATE reminders SET sent = 1 WHERE id = ?", (rid,))
        conn.commit()
    finally:
        conn.close()


def list_reminders(chat_id: int) -> list[tuple]:
    conn = _db()
    try:
        _reminders_db(conn)
        return conn.execute(
            "SELECT id, text, due FROM reminders WHERE chat_id = ? AND sent = 0 ORDER BY due ASC LIMIT 20",
            (chat_id,),
        ).fetchall()
    finally:
        conn.close()


def _docs_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS docs ("
        "chat_id INTEGER PRIMARY KEY, text TEXT, blocks BLOB, lang TEXT, ts REAL)"
    )


def _prefs_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS prefs (chat_id INTEGER PRIMARY KEY, model TEXT)"
    )
    try:
        conn.execute("ALTER TABLE prefs ADD COLUMN length TEXT")
    except sqlite3.OperationalError:
        pass


LENGTH_NAMES = {"short": "قصير", "normal": "عادي", "detailed": "مفصل"}
LENGTH_HINTS = {
    "short": "أجب باختصار شديد: أهم النقاط فقط، بأقل من 60 كلمة، بلا مقدمات.",
    "normal": "",
    "detailed": "أجب بتفصيل: شرح خطوة بخطوة مع مثال وسبب لكل خطوة.",
}


def get_length_pref(chat_id) -> str:
    if not chat_id:
        return "normal"
    conn = _db()
    try:
        _prefs_db(conn)
        row = conn.execute(
            "SELECT length FROM prefs WHERE chat_id = ?", (chat_id,)
        ).fetchone()
    finally:
        conn.close()
    return row[0] if row and row[0] in LENGTH_NAMES else "normal"


def set_length_pref(chat_id: int, choice: str) -> None:
    conn = _db()
    try:
        _prefs_db(conn)
        conn.execute(
            "INSERT INTO prefs (chat_id, length) VALUES (?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET length = excluded.length",
            (chat_id, choice),
        )
        conn.commit()
    finally:
        conn.close()


def get_model_pref(chat_id) -> str:
    if not chat_id:
        return "auto"
    conn = _db()
    try:
        _prefs_db(conn)
        row = conn.execute(
            "SELECT model FROM prefs WHERE chat_id = ?", (chat_id,)
        ).fetchone()
    finally:
        conn.close()
    return row[0] if row and row[0] in MODEL_NAMES else "auto"


def set_model_pref(chat_id: int, choice: str) -> None:
    conn = _db()
    try:
        _prefs_db(conn)
        conn.execute(
            "INSERT INTO prefs (chat_id, model) VALUES (?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET model = excluded.model",
            (chat_id, choice),
        )
        conn.commit()
    finally:
        conn.close()


def save_doc_state(chat_id: int, text: str, blocks: list, lang: str) -> None:
    import pickle

    blob = None
    try:
        total = sum(
            len(b[1][0]) for b in blocks if b and b[0] == "img" and isinstance(b[1], tuple)
        )
        if total <= 8 * 1024 * 1024:
            blob = pickle.dumps(blocks)
    except Exception:
        blob = None
    conn = _db()
    try:
        _docs_db(conn)
        conn.execute(
            "INSERT INTO docs (chat_id, text, blocks, lang, ts) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET text = excluded.text, blocks = excluded.blocks, "
            "lang = excluded.lang, ts = excluded.ts",
            (chat_id, text, blob, lang, time.time()),
        )
        conn.execute("DELETE FROM docs WHERE ts < ?", (time.time() - 86400 * 7,))
        conn.commit()
    finally:
        conn.close()


def load_doc_state(chat_id: int):
    conn = _db()
    try:
        _docs_db(conn)
        row = conn.execute(
            "SELECT text, blocks, lang, ts FROM docs WHERE chat_id = ?", (chat_id,)
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    if time.time() - (row[3] or 0) > 7 * 86400:
        return None
    blocks = []
    if row[1]:
        try:
            import pickle

            blocks = pickle.loads(row[1])
        except Exception:
            blocks = []
    return row[0], blocks, row[2] or "ar"


# --- progress, topics, error log -----------------------------------------


def _analytics_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS results ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, topic TEXT, "
        "score INTEGER NOT NULL, total INTEGER NOT NULL, ts REAL NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS errors ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, \"where\" TEXT, text TEXT)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS topics ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT, text TEXT)"
    )


def add_result(user_id: int, topic: str, score: int, total: int) -> None:
    conn = _db()
    try:
        _analytics_db(conn)
        conn.execute(
            "INSERT INTO results (user_id, topic, score, total, ts) VALUES (?, ?, ?, ?, ?)",
            (user_id, (topic or "عام")[:120], score, max(total, 1), time.time()),
        )
        conn.commit()
    finally:
        conn.close()


def progress_text(user_id: int) -> str:
    conn = _db()
    try:
        _analytics_db(conn)
        rows = conn.execute(
            "SELECT topic, score, total, ts FROM results WHERE user_id = ? ORDER BY ts DESC LIMIT 200",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        return (
            "📊 ما عندك نتائج بعد.\n"
            "جرب /quiz موضوع (اختبار بالأزرار) وبعدها نعرضلك تقدمك ونقاط ضعفك."
        )
    total_q = sum(r[2] for r in rows)
    total_ok = sum(r[1] for r in rows)
    avg = round(total_ok * 100 / max(total_q, 1))
    per: dict[str, list[int]] = {}
    for topic, score, total, ts in rows:
        p = per.setdefault(topic, [0, 0])
        p[0] += score
        p[1] += total
    lines = [
        f"📊 تقدمك: {len(rows)} اختبار — {total_ok} صح من {total_q} ({avg}%)",
        "",
        "آخر النتائج:",
    ]
    for topic, score, total, ts in rows[:5]:
        when = time.strftime("%m-%d", time.localtime(ts))
        lines.append(f"• {topic} — {score}/{total} ({when})")
    weak = []
    strong = []
    for topic, (ok, tot) in per.items():
        pct = ok * 100 / max(tot, 1)
        if pct < 60:
            weak.append((topic, round(pct)))
        elif pct >= 80:
            strong.append((topic, round(pct)))
    if weak:
        weak.sort(key=lambda x: x[1])
        lines.append("")
        lines.append("⚠️ مواضيع تحتاج مراجعة:")
        for topic, pct in weak[:6]:
            lines.append(f"• {topic} — {pct}%")
        lines.append(f"جرب: /quiz {weak[0][0]}")
    if strong:
        strong.sort(key=lambda x: -x[1])
        lines.append("")
        lines.append("💪 نقاط قوية: " + "، ".join(f"{t} ({p}%)" for t, p in strong[:4]))
    return "\n".join(lines)[:3900]


def record_error(where: str, text: str) -> None:
    try:
        conn = _db()
        try:
            _analytics_db(conn)
            conn.execute(
                "INSERT INTO errors (ts, \"where\", text) VALUES (?, ?, ?)",
                (time.time(), (where or "")[:60], (str(text) or "")[:500]),
            )
            conn.execute(
                "DELETE FROM errors WHERE id NOT IN (SELECT id FROM errors ORDER BY id DESC LIMIT 200)"
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        log.exception("record_error failed")


def errors_text() -> str:
    conn = _db()
    try:
        _analytics_db(conn)
        rows = conn.execute(
            "SELECT ts, \"where\", text FROM errors ORDER BY id DESC LIMIT 15"
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        return "✅ ما أكو أخطاء مسجلة."
    lines = ["🧾 آخر الأخطاء:"]
    for ts, where, text in rows:
        when = time.strftime("%m-%d %H:%M", time.localtime(ts))
        lines.append(f"• {when} [{where}] {text[:180]}")
    return "\n".join(lines)[:3900]


def add_topic(kind: str, text: str) -> None:
    if not text:
        return
    try:
        conn = _db()
        try:
            _analytics_db(conn)
            conn.execute(
                "INSERT INTO topics (ts, kind, text) VALUES (?, ?, ?)",
                (time.time(), kind, text.strip()[:120]),
            )
            conn.execute(
                "DELETE FROM topics WHERE id NOT IN (SELECT id FROM topics ORDER BY id DESC LIMIT 2000)"
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        log.exception("add_topic failed")


def topics_text() -> str:
    conn = _db()
    try:
        _analytics_db(conn)
        rows = conn.execute("SELECT kind, text FROM topics ORDER BY id DESC LIMIT 500").fetchall()
    finally:
        conn.close()
    if not rows:
        return "ما أكو طلبات مسجلة بعد."
    counts: dict[str, int] = {}
    kinds: dict[str, int] = {}
    for kind, text in rows:
        key = re.sub(r"\s+", " ", (text or "").strip().lower())
        if not key:
            continue
        counts[key] = counts.get(key, 0) + 1
        kinds[kind] = kinds.get(kind, 0) + 1
    top = sorted(counts.items(), key=lambda x: -x[1])[:15]
    lines = ["🔥 أكثر المواضيع المطلوبة:"]
    for t, c in top:
        lines.append(f"• {t} — {c}")
    lines.append("")
    lines.append("حسب النوع: " + "، ".join(f"{k}: {v}" for k, v in kinds.items()))
    return "\n".join(lines)[:3900]



def _wrong_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS wrongq ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, topic TEXT, "
        "payload TEXT NOT NULL, ts REAL NOT NULL, "
        "stage INTEGER NOT NULL DEFAULT 1, due REAL NOT NULL DEFAULT 0)"
    )
    cols = {row[1] for row in conn.execute("PRAGMA table_info(wrongq)")}
    if "stage" not in cols:
        conn.execute("ALTER TABLE wrongq ADD COLUMN stage INTEGER NOT NULL DEFAULT 1")
    if "due" not in cols:
        conn.execute("ALTER TABLE wrongq ADD COLUMN due REAL NOT NULL DEFAULT 0")
    if "ease" not in cols:
        conn.execute("ALTER TABLE wrongq ADD COLUMN ease REAL NOT NULL DEFAULT 2.5")
    if "interval" not in cols:
        conn.execute("ALTER TABLE wrongq ADD COLUMN interval REAL NOT NULL DEFAULT 1.0")


def save_wrong(user_id: int, topic: str, qs: list) -> None:
    import json

    try:
        conn = _db()
        try:
            _wrong_db(conn)
            now = time.time()
            conn.execute(
                "INSERT INTO wrongq (user_id, topic, payload, ts, stage, due) "
                "VALUES (?, ?, ?, ?, 1, ?)",
                (
                    user_id,
                    (topic or "عام")[:120],
                    json.dumps(qs, ensure_ascii=False),
                    now,
                    now + 86400,
                ),
            )
            conn.execute(
                "DELETE FROM wrongq WHERE user_id = ? AND id NOT IN "
                "(SELECT id FROM wrongq WHERE user_id = ? ORDER BY id DESC LIMIT 300)",
                (user_id, user_id),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        log.exception("save_wrong failed")


def due_wrong(user_id: int, limit: int = 5, any_time: bool = False) -> list:
    """Wrong questions whose review time has come; each carries its row id."""
    import json

    out: list = []
    conn = _db()
    try:
        _wrong_db(conn)
        if any_time:
            rows = conn.execute(
                "SELECT id, payload FROM wrongq WHERE user_id = ? "
                "ORDER BY due ASC, id ASC LIMIT 20",
                (user_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, payload FROM wrongq WHERE user_id = ? AND due <= ? "
                "ORDER BY due ASC, id ASC LIMIT 20",
                (user_id, time.time()),
            ).fetchall()
        for rid, payload in rows:
            try:
                qs = json.loads(payload)
            except Exception:
                continue
            row_qs = [q for q in qs if isinstance(q, dict) and q.get("opts")]
            if not row_qs:
                continue
            # لا نقسم صفًا على مراجعتين: إما نعرض كل أسئلته أو نؤجله للمرة القادمة
            if out and len(out) + len(row_qs) > limit:
                break
            for q in row_qs:
                q = dict(q)
                q["_rid"] = rid
                out.append(q)
            if len(out) >= limit:
                break
    finally:
        conn.close()
    return out


def reschedule_wrong(user_id: int, rids: list, wrong_rids: set) -> None:
    """SM-2 style spacing: 1, 3, 7 days then interval * ease; a miss resets to 1 day."""
    conn = _db()
    try:
        _wrong_db(conn)
        for rid in rids:
            row = conn.execute(
                "SELECT stage, ease, interval FROM wrongq WHERE id = ? AND user_id = ?",
                (rid, user_id),
            ).fetchone()
            if not row:
                continue
            stage = int(row[0] or 1)
            ease = float(row[1] or 2.5)
            interval = float(row[2] or 1.0)
            if rid in wrong_rids:
                ease = max(1.3, ease - 0.20)
                interval = 1.0
                stage = 1
            else:
                if stage == 1:
                    interval = 3.0
                elif stage == 2:
                    interval = 7.0
                else:
                    interval = round(interval * ease, 1)
                ease = min(2.8, ease + 0.10)
                stage += 1
            interval = min(interval, 60.0)
            if stage > 6 and interval >= 60:
                conn.execute(
                    "DELETE FROM wrongq WHERE id = ? AND user_id = ?", (rid, user_id)
                )
            else:
                conn.execute(
                    "UPDATE wrongq SET stage = ?, ease = ?, interval = ?, due = ? "
                    "WHERE id = ? AND user_id = ?",
                    (stage, ease, interval, time.time() + interval * 86400, rid, user_id),
                )
        conn.commit()
    finally:
        conn.close()


def pop_wrong(user_id: int, limit: int = 5) -> list:
    import json

    out: list = []
    used: list = []
    conn = _db()
    try:
        _wrong_db(conn)
        rows = conn.execute(
            "SELECT id, payload FROM wrongq WHERE user_id = ? ORDER BY id DESC LIMIT 20",
            (user_id,),
        ).fetchall()
        for rid, payload in rows:
            try:
                qs = json.loads(payload)
            except Exception:
                continue
            for q in qs:
                if len(out) < limit and isinstance(q, dict) and q.get("opts"):
                    out.append(q)
                    if rid not in used:
                        used.append(rid)
            if len(out) >= limit:
                break
        if used:
            conn.execute(
                "DELETE FROM wrongq WHERE id IN (%s)" % ",".join("?" * len(used)), tuple(used)
            )
        conn.commit()
    finally:
        conn.close()
    return out


_AR_DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]


def _baghdad_now() -> datetime:
    try:
        return datetime.now(ZoneInfo("Asia/Baghdad"))
    except Exception:
        return datetime.now()


def now_note() -> str:
    dt = _baghdad_now()
    return (
        f"الوقت الحالي: {dt.strftime('%Y-%m-%d %H:%M')} "
        f"({_AR_DAYS[dt.weekday()]})، توقيت بغداد."
    )


def parse_natural_when(text: str):
    """Read «بعد ساعة / بعد 10 دقايق / الساعة 6:30» from a message. Returns (due, rest) or (None, None)."""
    now = time.time()
    t = (text or "").strip()
    m = re.search(
        r"بعد\s+(?:(\d+)\s*)?(?:و\s*)?(نص|نصف|ربع)?\s*"
        r"(دقيقتين|دقيقتان|دقيقة|دقيقه|دقائق|دقايق|ساعة|ساعه|ساعات|ساعتين|يومين|يوم|أيام|ايام|أسبوع|اسبوع)",
        t,
    )
    if m:
        has_num = bool(m.group(1))
        pre = m.group(2)
        unit = m.group(3)
        cut_end = m.end()
        post = None
        if not pre:
            pm = re.search(r"^\s*و\s*(نص|نصف|ربع)", t[m.end(): m.end() + 20])
            if pm:
                post = pm.group(1)
                cut_end = m.end() + pm.end()
        dual = unit in ("دقيقتين", "دقيقتان", "ساعتين", "يومين")
        if dual:
            num = 2.0
        elif has_num:
            num = float(m.group(1))
        elif pre:
            num = 0.0
        else:
            num = 1.0
        frac = pre or post
        if frac in ("نص", "نصف"):
            num += 0.5
        elif frac == "ربع":
            num += 0.25
        if unit.startswith("دق"):
            secs = num * 60
        elif unit.startswith("ساع"):
            secs = num * 3600
        elif unit in ("يوم", "يومين", "أيام", "ايام"):
            secs = num * 86400
        else:
            secs = num * 7 * 86400
        rest = t[: m.start()] + " " + t[cut_end:]
        return now + secs, rest
    m = re.search(
        r"(?:الساعة|الساعه)\s*(\d{1,2})(?::(\d{2}))?\s*"
        r"(صباحا|صباحاً|الصبح|مساء|مساءً|العصر|عصرا|عصراً|ليلا|ليلاً|الليل|بالليل|بليل)?",
        t,
    )
    if m:
        hh = int(m.group(1))
        mm = int(m.group(2) or 0)
        ap = m.group(3) or ""
        if any(k in ap for k in ("مسا", "عصر", "ليل")):
            if hh < 12:
                hh += 12
        elif ("صباح" in ap or "الصبح" in ap) and hh == 12:
            hh = 0
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            return None, None
        lt = time.localtime(now)
        target = time.mktime(
            (lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, 0, 0, 0, -1)
        )
        if target <= now:
            target += 86400
        rest = t[: m.start()] + " " + t[m.end():]
        return target, rest
    return None, None


def parse_when(token: str):
    token = token.lower().strip()
    try:
        if token.endswith("m"):
            return time.time() + int(token[:-1]) * 60
        if token.endswith("h"):
            return time.time() + int(token[:-1]) * 3600
        if token.endswith("d"):
            return time.time() + int(token[:-1]) * 86400
        if ":" in token:
            hh, mm = token.split(":", 1)
            now = time.localtime()
            target = time.mktime(
                (now.tm_year, now.tm_mon, now.tm_mday, int(hh), int(mm), 0, 0, 0, -1)
            )
            if target <= time.time():
                target += 86400
            return target
    except (ValueError, OverflowError):
        return None
    return None


# --------------------------------------------------------------------------
# Gemini calls
# --------------------------------------------------------------------------

class GeminiError(RuntimeError):
    pass


def _openai_msgs(contents: list[dict], system: str | None) -> list[dict]:
    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    for c in contents:
        role = "assistant" if c.get("role") == "model" else "user"
        txt = "".join(
            p.get("text", "") for p in c.get("parts", []) if isinstance(p, dict)
        )
        if txt.strip():
            msgs.append({"role": role, "content": txt})
    return msgs


async def _cf_generate(contents: list[dict], system: str | None, max_tokens: int) -> str:
    """Cloudflare Workers AI (llama-3.3-70b) as a third text provider."""
    msgs = _openai_msgs(contents, system)
    if not msgs:
        raise GeminiError("لا يوجد نص للإرسال")
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}/ai/run/"
        + CF_TEXT_MODEL
    )
    body = {"messages": msgs, "max_tokens": max_tokens}
    async with httpx.AsyncClient(timeout=180) as client:
        r = await client.post(
            url,
            headers={"Authorization": "Bearer " + CF_API_TOKEN, "Content-Type": "application/json"},
            json=body,
        )
    if r.status_code != 200:
        raise GeminiError(f"Cloudflare ({r.status_code}): {r.text[:200]}")
    data = r.json()
    try:
        text = (data["result"]["response"] or "").strip()
    except (KeyError, TypeError):
        text = ""
    if not text:
        raise GeminiError("Cloudflare ما رجّع رد")
    return repair_mojibake(fix_arabic_letters(strip_md(text)))


async def _backup_generate(contents: list[dict], system: str | None, max_tokens: int) -> str:
    """Second AI provider used when Gemini's free quota runs out."""
    msgs = _openai_msgs(contents, system)
    if not msgs:
        raise GeminiError("لا يوجد نص للإرسال للمزوّد البديل")

    if OPENROUTER_API_KEY:
        url = "https://openrouter.ai/api/v1/chat/completions"
        headers = {
            "Authorization": "Bearer " + OPENROUTER_API_KEY,
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/adin199011-gif/ai-adm-bot",
            "X-Title": "AI ADM",
        }
        model = BACKUP_AI_MODEL or "meta-llama/llama-3.3-70b-instruct:free"
    elif GROQ_API_KEY:
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {
            "Authorization": "Bearer " + GROQ_API_KEY,
            "Content-Type": "application/json",
        }
        model = BACKUP_AI_MODEL or "openai/gpt-oss-120b"
    else:
        url = "https://text.pollinations.ai/openai"
        headers = {"Content-Type": "application/json"}
        model = BACKUP_AI_MODEL or "openai"

    body = {"model": model, "messages": msgs, "max_tokens": max_tokens, "temperature": 0.7}
    async with httpx.AsyncClient(timeout=180) as client:
        r = await client.post(url, headers=headers, json=body)
    if r.status_code != 200:
        raise GeminiError(f"المزوّد البديل ردّ ({r.status_code})")
    data = r.json()
    try:
        text = (data["choices"][0]["message"]["content"] or "").strip()
    except (KeyError, IndexError, TypeError):
        text = ""
    if not text:
        raise GeminiError("المزوّد البديل ما رجّع رد")
    return repair_mojibake(fix_arabic_letters(strip_md(text)))


async def _any_backup_generate(contents: list[dict], system: str | None, max_tokens: int) -> str:
    """Try Groq/OpenRouter, then Cloudflare, then keyless Pollinations text."""
    errors = []
    try:
        return await _backup_generate(contents, system, max_tokens)
    except Exception as e:
        errors.append(str(e))
    if CF_ACCOUNT_ID and CF_API_TOKEN:
        try:
            return await _cf_generate(contents, system, max_tokens)
        except Exception as e:
            errors.append(str(e))
    raise GeminiError(" | ".join(errors) or "المزوّد البديل ما رجّع رد")


async def _gemini_call(
    contents: list[dict], system: str | None = None, max_tokens: int = 2048,
    model: str | None = None,
) -> str:
    url = GEMINI_URL.format(model=model or GEMINI_MODEL)
    body: dict = {
        "contents": contents,
        "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.7},
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    r = None
    for attempt in range(3):
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=15)) as client:
                r = await client.post(
                    url,
                    headers={"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"},
                    json=body,
                )
        except (httpx.TimeoutException, httpx.TransportError) as e:
            if attempt < 2:
                await asyncio.sleep(2 * (attempt + 1))
                continue
            raise GeminiError("انقطعت الاتصال بمزوّد الذكاء الاصطناعي، جرّب مرة ثانية.") from e
        if r.status_code in (500, 502, 503, 504, 529):
            if attempt < 2:
                await asyncio.sleep(2 * (attempt + 1))
                continue
            raise GeminiError("الموديل عليه ازدحام هسه، جرّب بعد دقيقة.")
        break
    if r.status_code == 429:
        raise GeminiError("الحصة المجانية اليومية خلصت أو صار ازدحام. جرّب بعد شوية.")
    if r.status_code != 200:
        log.warning("gemini status %s: %s", r.status_code, (r.text or "")[:300])
        raise GeminiError(f"خطأ من مزوّد الذكاء الاصطناعي ({r.status_code}). جرّب مرة ثانية.")
    data = r.json()
    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
    except (KeyError, IndexError, TypeError):
        text = ""
    if not text:
        reason = ""
        if data.get("candidates"):
            reason = data["candidates"][0].get("finishReason", "")
        raise GeminiError(f"ما وصلني رد من الموديل. {reason}".strip())
    out = repair_mojibake(fix_arabic_letters(strip_md(text)))
    if data["candidates"][0].get("finishReason") == "MAX_TOKENS":
        out += "\n\n⚠️ تنبيه: الرد انقطع لأنه وصل الحد الأقصى، فهو ناقص."
    return out


async def gemini_generate(
    contents: list[dict], system: str | None = None, max_tokens: int = 2048,
    model: str | None = None, chat_id=None,
) -> str:
    has_image = any(
        isinstance(p, dict) and ("inlineData" in p or "inline_data" in p)
        for c in contents
        for p in c.get("parts", [])
    )
    pref = "auto" if has_image else get_model_pref(chat_id)
    if pref == "groq":
        try:
            return await _any_backup_generate(contents, system, max_tokens)
        except Exception as e:
            log.warning("chosen provider failed, trying gemini: %s", e)
            return await _gemini_call(
                contents, system=system, max_tokens=max_tokens, model=model
            )
    if pref == "cloudflare":
        try:
            return await _cf_generate(contents, system, max_tokens)
        except Exception as e:
            log.warning("chosen provider cloudflare failed, trying gemini: %s", e)
            return await _gemini_call(
                contents, system=system, max_tokens=max_tokens, model=model
            )
    try:
        return await _gemini_call(contents, system=system, max_tokens=max_tokens, model=model)
    except Exception as e:
        if has_image or pref == "gemini":
            raise
        try:
            out = await _any_backup_generate(contents, system, max_tokens)
            log.warning("gemini failed, used backup provider: %s", e)
            return out
        except Exception as be:
            log.warning("backup provider also failed: %s", be)
            raise e


COND_CACHE: dict[int, str] = {}
PDF_LOCK = asyncio.Lock()


class PerChatProcessor(BaseUpdateProcessor):
    """Different chats run concurrently; updates of one chat run one by one."""

    def __init__(self) -> None:
        super().__init__(max_concurrent_updates=256)
        self._locks: dict[int, asyncio.Lock] = {}

    async def do_process_update(self, update, coroutine) -> None:
        chat = getattr(update, "effective_chat", None)
        if chat is None:
            await coroutine
            return
        async with self._locks.setdefault(chat.id, asyncio.Lock()):
            await coroutine

    async def initialize(self) -> None:
        pass

    async def shutdown(self) -> None:
        pass

CHUNK_PROMPT = (
    "هذا جزء {i} من {n} من ملف دراسي. لخّص هذا الجزء تلخيصاً كاملاً ومركزاً "
    "يحفظ كل الأفكار والأرقام والأسماء والقواعد المهمة، بنقاط مرتبة بلا حذف معلومات، "
    "بلغة محتوى الملف نفسه، وبدون أي تنسيق ماركداون:\n\n"
)


def split_chunks(text: str, size: int = CHUNK_CHARS) -> list[str]:
    """Split on line/word boundaries; also handles one very long line."""
    chunks: list[str] = []
    while len(text) > size:
        cut = text.rfind("\n", 0, size)
        if cut < size // 2:
            cut = text.rfind(" ", 0, size)
        if cut < size // 2:
            cut = size
        chunks.append(text[:cut])
        text = text[cut:]
    if text.strip():
        chunks.append(text)
    return chunks


async def condense_text(chat_id, text: str) -> str:
    """Summarize a long file part by part. Fails loudly if any part fails."""
    if len(text) <= CHUNK_CHARS:
        return text
    chunks = split_chunks(text)
    parts: list[str] = []
    n = len(chunks)
    for i, ch in enumerate(chunks, 1):
        for attempt in range(3):
            try:
                s = await gemini_generate(
                    [{"role": "user", "parts": [{"text": CHUNK_PROMPT.format(i=i, n=n) + ch}]}],
                    max_tokens=4000,
                    chat_id=chat_id,
                )
                break
            except Exception as e:
                log.warning("chunk %s/%s attempt %s failed: %s", i, n, attempt + 1, e)
                if attempt == 2:
                    raise GeminiError(
                        f"فشل تلخيص الجزء {i} من {n}، فما طلعت ملخص ناقص. جرّب مرة ثانية بعد شوية."
                    ) from e
                await asyncio.sleep(5 * (attempt + 1))
        parts.append(f"[الجزء {i}]\n{s}")
    return "\n\n".join(parts)


VISION_REFUSAL_HINTS = (
    "لا يمكنني رؤية",
    "لا أستطيع رؤية",
    "لا يمكنني رؤيه",
    "لا أرى الصور",
    "لا يمكنني رؤية الصور",
    "لا تظهر عندي الصورة",
    "لم تصلني صورة",
    "can't see the image",
    "cannot see the image",
    "can't view the image",
    "cannot view the image",
    "i cannot see",
    "i can't see",
)


async def vision_reply(chat_id: int, user_parts: list[dict], user_note: str) -> str:
    models = [GEMINI_MODEL]
    extra = os.environ.get("GEMINI_VISION_MODEL", "").strip()
    if extra:
        models.append(extra)
    for m in ("gemini-2.5-flash", "gemini-2.0-flash"):
        if m not in models:
            models.append(m)
    last_error = None
    for m in models:
        contents = get_history(chat_id) + [{"role": "user", "parts": user_parts}]
        try:
            answer = await gemini_generate(
                contents, system=SYSTEM_CHAT, max_tokens=2048, model=m, chat_id=chat_id
            )
        except Exception as e:
            last_error = e
            continue
        low = (answer or "").lower()
        if any(h in low for h in VISION_REFUSAL_HINTS):
            last_error = GeminiError("الموديل ما شاف الصورة")
            continue
        add_history(chat_id, "user", user_note)
        add_history(chat_id, "model", answer)
        return answer
    raise GeminiError(str(last_error) if last_error else "ما كدرت أقرا الصورة")


_PERSONAL_QUERY_RE = re.compile(
    r"(?:امتحاني|مستواي|تقدمي|درجاتي|أخطائي|مراجعتي|خطتي|جدولي|اسمي|تذكر|أتذكر|"
    r"الساعة|الوقت|التاريخ|اليوم|باجر|باچر|امس|أمس|البارحة|سياق الرد|آخر رسالة|"
    r"my\s+exam|today|tomorrow|what\s+time)",
    re.I,
)


def _is_truncated(text: str) -> bool:
    return "الرد انقطع لأنه وصل الحد الأقصى" in (text or "")


def _is_cacheable(user_note: str, has_history: bool, has_memory: bool) -> bool:
    if not user_note or len(user_note.strip()) < CACHE_MIN_LEN:
        return False
    if _PERSONAL_QUERY_RE.search(user_note):
        return False
    if "سياق الرد" in user_note:
        return False
    return True


def _is_globally_cacheable(user_note: str, has_memory: bool) -> bool:
    if has_memory or len((user_note or "").strip()) < 24:
        return False
    if "سياق الرد" in user_note or _PERSONAL_QUERY_RE.search(user_note):
        return False
    return True


async def chat_reply(chat_id: int, user_parts: list[dict], user_note: str) -> str:
    length_pref = get_length_pref(chat_id)
    text_only = all("text" in p for p in user_parts)
    mem = memory_block(chat_id)
    hist = get_history(chat_id)
    if text_only and _is_cacheable(user_note, bool(hist), bool(mem)):
        cached = cache_get(chat_id, user_note, length_pref)
        if cached and not _is_truncated(cached):
            add_history(chat_id, "user", user_note)
            add_history(chat_id, "model", cached)
            return cached
        if _is_globally_cacheable(user_note, bool(mem)):
            gcached = gcache_get(user_note, length_pref)
            if gcached and not _is_truncated(gcached):
                add_history(chat_id, "user", user_note)
                add_history(chat_id, "model", gcached)
                return gcached
    contents = hist + [{"role": "user", "parts": user_parts}]
    system = SYSTEM_CHAT
    hint = LENGTH_HINTS.get(length_pref, "")
    if hint:
        system = system + "\n" + hint
    system = system + "\n" + now_note()
    if mem:
        system = system + "\n\n" + mem
    answer = await gemini_generate(
        contents, system=system, max_tokens=2048, chat_id=chat_id
    )
    add_history(chat_id, "user", user_note)
    add_history(chat_id, "model", answer)
    if text_only and not _is_truncated(answer):
        if _is_cacheable(user_note, bool(hist), bool(mem)):
            cache_put(chat_id, user_note, length_pref, answer)
        if _is_globally_cacheable(user_note, bool(mem)):
            gcache_put(user_note, length_pref, answer)
    bump_usage(chat_id, "chat")
    asyncio.create_task(_maybe_extract_memory(chat_id, user_note))
    return answer


GEMINI_STREAM_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
)


async def _safe_edit(message, text: str) -> bool:
    for attempt in (0, 1):
        try:
            await message.edit_text(text)
            return True
        except Exception as e:
            name = type(e).__name__
            if "not modified" in str(e).lower():
                return True
            if attempt == 0 and name == "RetryAfter":
                wait = getattr(e, "retry_after", 4) or 4
                await asyncio.sleep(min(8, float(wait) + 1))
                continue
            if attempt == 0 and name in ("TimedOut", "NetworkError"):
                await asyncio.sleep(2)
                continue
            log.warning("edit failed: %s", e)
            return False
    return False


def _extract_json(text: str):
    if not text:
        return None
    t = (text or "").strip()
    i = t.find("{")
    j = t.rfind("}")
    if i < 0 or j < i:
        return None
    try:
        obj = json.loads(t[i:j + 1])
    except Exception:
        return None
    return obj if isinstance(obj, dict) else None


def _live_clean(text: str) -> str:
    return repair_mojibake(fix_arabic_letters(text or ""))


def _final_clean(text: str) -> str:
    return repair_mojibake(fix_arabic_letters(strip_md(text or "")))


async def _reply_chunks(msg, text: str, first_msg=None) -> None:
    """Split cleanly on newlines/spaces under Telegram's 4096-char limit."""
    full = text or ""
    text = full
    limit = 3990
    chunks: list[str] = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = text.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")
    chunks.append(text)
    last_msg = None
    for idx, part in enumerate(chunks):
        if idx == 0 and first_msg is not None:
            try:
                if first_msg.text != part:
                    if await _safe_edit(first_msg, part):
                        last_msg = first_msg
                    else:
                        last_msg = await msg.reply_text(part)
                else:
                    last_msg = first_msg
                continue
            except Exception as e:
                if "not modified" in str(e).lower():
                    last_msg = first_msg
                    continue
                last_msg = await msg.reply_text(part)
                continue
        if idx:
            await asyncio.sleep(0.3)
        last_msg = await msg.reply_text(part)
    try:
        await smart_buttons.maybe_attach(msg, last_msg, full)
    except Exception as e:
        log.debug("smart_buttons attach failed: %s", e)


async def chat_reply_stream(msg, chat_id: int, user_parts: list[dict], user_note: str) -> None:
    """Reply live (streamed); uses cache + memory; never double-calls Gemini on normal finish."""
    has_image = any(
        isinstance(p, dict) and ("inlineData" in p or "inline_data" in p)
        for p in user_parts
    )
    if has_image or get_model_pref(chat_id) not in ("auto", "gemini"):
        answer = await chat_reply(chat_id, user_parts, user_note)
        await _reply_chunks(msg, answer)
        return

    length_pref = get_length_pref(chat_id)
    text_only = all("text" in p for p in user_parts)
    mem = memory_block(chat_id)
    hist = get_history(chat_id)
    if text_only and _is_cacheable(user_note, bool(hist), bool(mem)):
        cached = cache_get(chat_id, user_note, length_pref)
        if cached and not _is_truncated(cached):
            add_history(chat_id, "user", user_note)
            add_history(chat_id, "model", cached)
            bump_usage(chat_id, "chat")
            await _reply_chunks(msg, cached)
            return
        if _is_globally_cacheable(user_note, bool(mem)):
            gcached = gcache_get(user_note, length_pref)
            if gcached and not _is_truncated(gcached):
                add_history(chat_id, "user", user_note)
                add_history(chat_id, "model", gcached)
                bump_usage(chat_id, "chat")
                await _reply_chunks(msg, gcached)
                return

    contents = hist + [{"role": "user", "parts": user_parts}]
    system = SYSTEM_CHAT
    hint = LENGTH_HINTS.get(length_pref, "")
    if hint:
        system = system + "\n" + hint
    system = system + "\n" + now_note()
    if mem:
        system = system + "\n\n" + mem
    body = {
        "contents": contents,
        "generationConfig": {"maxOutputTokens": 2048, "temperature": 0.7},
        "systemInstruction": {"parts": [{"text": system}]},
    }
    url = GEMINI_STREAM_URL.format(model=GEMINI_MODEL)

    answer = ""
    live = None
    last = 0.0
    last_len = 0
    edits = 0
    failed = False
    completed = False
    rate_limited = False
    truncated = False
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=15)) as client:
            async with client.stream(
                "POST",
                url,
                headers={
                    "x-goog-api-key": GEMINI_API_KEY,
                    "Content-Type": "application/json",
                },
                json=body,
            ) as r:
                if r.status_code == 429:
                    rate_limited = True
                    failed = True
                    log.warning("stream 429")
                elif r.status_code != 200:
                    failed = True
                    log.warning(
                        "stream status %s: %s", r.status_code, (await r.aread())[:300]
                    )
                else:
                    async for line in r.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if not payload:
                            continue
                        if payload == "[DONE]":
                            completed = True
                            continue
                        try:
                            chunk = json.loads(payload)
                            cands = chunk.get("candidates") or []
                            if not cands:
                                continue
                            cand = cands[0]
                        except Exception:
                            continue
                        fr = cand.get("finishReason")
                        if fr:
                            completed = True
                            if fr == "MAX_TOKENS":
                                truncated = True
                        parts = (cand.get("content") or {}).get("parts") or []
                        piece = "".join(
                            p.get("text", "") for p in parts if isinstance(p, dict)
                        )
                        if not piece:
                            continue
                        answer += piece
                        now = time.time()
                        if live is None and len(answer) >= 25:
                            live = await msg.reply_text(_live_clean(answer)[:4000] + "…")
                            last = now
                            last_len = len(answer)
                        elif (
                            live is not None
                            and now - last >= 1.8
                            and edits < 25
                            and len(answer) - last_len >= 50
                        ):
                            await _safe_edit(live, _live_clean(answer)[:4000] + "…")
                            last = now
                            last_len = len(answer)
                            edits += 1
    except Exception as e:
        log.warning("stream failed: %s", e)
        failed = True

    if failed or not completed:
        if rate_limited:
            try:
                answer_full = await _any_backup_generate(contents, system, 2048)
                add_history(chat_id, "user", user_note)
                add_history(chat_id, "model", answer_full)
                bump_usage(chat_id, "chat")
                await _reply_chunks(msg, answer_full, first_msg=live)
                return
            except Exception:
                pass
        if live is not None and answer:
            await _safe_edit(live, _final_clean(answer)[:4000] + "\n\n⏳ أكمل…")
        answer_full = await chat_reply(chat_id, user_parts, user_note)
        await _reply_chunks(msg, answer_full, first_msg=live)
        return

    final = _final_clean(answer)
    if not final:
        answer_full = await chat_reply(chat_id, user_parts, user_note)
        await _reply_chunks(msg, answer_full, first_msg=live)
        return
    if truncated:
        final += "\n\n⚠️ تنبيه: الرد انقطع لأنه وصل الحد الأقصى، فهو ناقص."
    add_history(chat_id, "user", user_note)
    add_history(chat_id, "model", final)
    if text_only and not truncated:
        if _is_cacheable(user_note, bool(hist), bool(mem)):
            cache_put(chat_id, user_note, length_pref, final)
        if _is_globally_cacheable(user_note, bool(mem)):
            gcache_put(user_note, length_pref, final)
    bump_usage(chat_id, "chat")
    asyncio.create_task(_maybe_extract_memory(chat_id, user_note))
    await _reply_chunks(msg, final, first_msg=live)


# --------------------------------------------------------------------------
# image generation
# --------------------------------------------------------------------------

async def gemini_image(prompt: str) -> bytes:
    url = GEMINI_URL.format(model=GEMINI_IMAGE_MODEL)
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
    }
    async with httpx.AsyncClient(timeout=180) as client:
        r = await client.post(
            url,
            headers={"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"},
            json=body,
        )
    if r.status_code != 200:
        raise GeminiError(f"Gemini صورة ({r.status_code}): {r.text[:200]}")
    data = r.json()
    for part in data["candidates"][0]["content"]["parts"]:
        inline = part.get("inlineData") or part.get("inline_data")
        if inline and inline.get("data"):
            return base64.b64decode(inline["data"])
    raise GeminiError("ما وصلت صورة من الموديل.")


POLL_SIZES = {"1:1": (1024, 1024), "16:9": (1280, 720), "9:16": (720, 1280), "4:3": (1024, 768)}


async def pollinations_image(prompt: str, aspect: str = "1:1") -> bytes:
    base = POLLINATIONS_URL.format(prompt=urllib.parse.quote(prompt))
    sep = "&" if "?" in base else "?"
    pw, ph = POLL_SIZES.get(aspect, (1024, 1024))
    last_status = None
    for attempt in range(2):
        url = f"{base}{sep}width={pw}&height={ph}&seed={int(time.time()) + attempt}"
        async with httpx.AsyncClient(timeout=180, follow_redirects=True) as client:
            r = await client.get(url)
        last_status = r.status_code
        if r.status_code == 200 and r.content and "image" in r.headers.get("content-type", ""):
            return r.content
        if attempt == 0:
            wait = 15
            ra = r.headers.get("retry-after")
            if ra:
                try:
                    wait = int(float(ra))
                except ValueError:
                    pass
            await asyncio.sleep(max(5, min(wait, 30)))
    if last_status == 402:
        raise GeminiError("خدمة الصور المجانية عندها حد صورة كل 45 ثانية. جرّب بعد دقيقة.")
    if last_status != 200:
        raise GeminiError(f"خدمة الصور ردّت ({last_status}). جرّب بعد شوية.")
    raise GeminiError("خدمة الصور ما رجّعت صورة. جرّب بعد شوية.")


async def cf_image(prompt: str) -> bytes:
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}/ai/run/"
        + CF_IMAGE_MODEL
    )
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(
            url,
            headers={"Authorization": "Bearer " + CF_API_TOKEN},
            json={"prompt": prompt[:2048], **({"steps": 6} if "flux-1-schnell" in CF_IMAGE_MODEL else {})},
        )
    if r.status_code != 200:
        raise GeminiError(f"Cloudflare ({r.status_code}): {r.text[:200]}")
    data = r.json()
    try:
        img = data["result"]["image"]
    except (KeyError, TypeError):
        raise GeminiError("Cloudflare ما رجّع صورة.")
    return base64.b64decode(img)


async def hf_image(prompt: str) -> bytes:
    url = "https://router.huggingface.co/hf-inference/models/" + HF_IMAGE_MODEL
    async with httpx.AsyncClient(timeout=180) as client:
        r = await client.post(
            url,
            headers={"Authorization": "Bearer " + HF_TOKEN, "Content-Type": "application/json"},
            json={"inputs": prompt},
        )
    if r.status_code != 200 or not r.content:
        raise GeminiError(f"Hugging Face ({r.status_code}).")
    if "image" not in r.headers.get("content-type", ""):
        raise GeminiError("Hugging Face ما رجّع صورة.")
    return r.content


async def together_image(prompt: str) -> bytes:
    url = "https://api.together.xyz/v1/images/generations"
    body = {
        "model": TOGETHER_IMAGE_MODEL,
        "prompt": prompt,
        "width": 1024,
        "height": 1024,
        "steps": 4,
        "n": 1,
        "response_format": "b64_json",
    }
    async with httpx.AsyncClient(timeout=180) as client:
        r = await client.post(
            url,
            headers={
                "Authorization": "Bearer " + TOGETHER_API_KEY,
                "Content-Type": "application/json",
            },
            json=body,
        )
    if r.status_code != 200:
        raise GeminiError(f"Together ({r.status_code}): {r.text[:200]}")
    data = r.json()
    try:
        b64 = data["data"][0]["b64_json"]
    except (KeyError, IndexError, TypeError):
        raise GeminiError("Together ما رجّع صورة.")
    return base64.b64decode(b64)


ARABIC_RE = re.compile(r"[\u0600-\u06FF]")


IMG_SCHEMA_PROMPT = (
    "Turn this image request (Arabic, possibly Iraqi dialect) into a JSON plan for an image "
    "generator. Return ONLY JSON, no explanation, no Arabic letters:\n"
    '{"subject":"...","style":"...","lighting":"...","mood":"...","composition":"...",'
    '"background":"...","aspect":"1:1|4:3|16:9|9:16","keywords":["...","..."]}\n'
    "Perceive the real intent, pick the best aspect for the subject, and give 3-6 keywords.\n\n"
)


async def _structured_prompt(text: str):
    """Ask Gemini for a JSON plan and flatten it to one English prompt. None on failure."""
    try:
        raw = await asyncio.wait_for(
            gemini_generate(
                [{"role": "user", "parts": [{"text": IMG_SCHEMA_PROMPT + text[:1500]}]}],
                max_tokens=600,
            ),
            timeout=25,
        )
    except Exception as e:
        log.warning("structured prompt failed: %s", type(e).__name__)
        return None
    if not raw or ARABIC_RE.search(raw):
        return None
    i, j = raw.find("{"), raw.rfind("}")
    if i < 0 or j < i:
        return None
    try:
        d = json.loads(raw[i:j + 1])
    except Exception:
        return None
    if not isinstance(d, dict):
        return None
    parts = []
    for key, label in (
        ("subject", ""),
        ("background", "background"),
        ("lighting", "lighting"),
        ("composition", "composition"),
        ("style", "art style"),
        ("mood", "mood"),
    ):
        v = str(d.get(key) or "").strip()
        if v:
            parts.append(v if not label else f"{label}: {v}")
    kws = [str(k).strip() for k in (d.get("keywords") or []) if str(k).strip()][:6]
    if kws:
        parts.append(", ".join(kws))
    out = ", ".join(parts).strip()
    if len(out) < 12 or ARABIC_RE.search(out):
        return None
    return out


async def to_english(text: str) -> str:
    """Turn an Arabic description into an English image prompt."""
    if not ARABIC_RE.search(text):
        return text
    # 0) structured JSON plan (richer and more consistent)
    plan = await _structured_prompt(text)
    if plan:
        return plan
    # 1) Gemini understands Iraqi dialect and can add visual detail
    try:
        out = await asyncio.wait_for(
            gemini_generate(
                [{"role": "user", "parts": [{"text":
                    "You are an expert at writing prompts for image generators. Rewrite this "
                    "image request (Arabic, possibly Iraqi dialect) as ONE rich English prompt "
                    "for a single image: the requested subject first, then concrete visual "
                    "detail (shape, clothing, setting, background, lighting, colors, camera "
                    "angle, style such as photo or illustration, mood). Do not add other main "
                    "subjects and do not change what was asked. If the request mentions a "
                    "famous brand, character or public figure, describe it visually instead "
                    "of naming it. Write no Arabic letters. Return only the prompt, about "
                    "50-70 words.\n\n" + text[:1500]}]}],
                max_tokens=1000,
            ),
            timeout=30,
        )
        if out.strip() and not ARABIC_RE.search(out):
            return out.strip()
        log.warning("gemini image prompt unusable")
    except Exception as e:
        log.warning("gemini image prompt failed: %s", type(e).__name__)
    # 2) literal translation
    try:
        translator = GoogleTranslator(source="auto", target="en")
        result = await asyncio.wait_for(
            asyncio.to_thread(translator.translate, text[:4500]), timeout=10
        )
        if result and not ARABIC_RE.search(result):
            return result
        log.warning("translation returned no English")
    except Exception as e:
        log.warning("translation failed: %s", type(e).__name__)
    record_error("img-translate", "no English prompt, sent original text")
    return text


_AR_RE = re.compile(r"[\u0600-\u06FF]")


async def _arabic_overlay_image(msg, prompt: str) -> bool:
    """Draw requested Arabic text ourselves (Amiri) over a generated background."""
    import io as _io

    from PIL import Image, ImageDraw, ImageFont, features

    plan_prompt = (
        "الطلب التالي لصورة فيها كتابة عربية. أعد JSON فقط بهذا الشكل:\n"
        '{"text":"النص العربي الذي يجب كتابته حرفياً وكلمات قليلة","scene":"English scene description, no text"}\n'
        "text = الكلمة أو العبارة العربية المطلوب كتابتها بالصورة فقط.\n\nالطلب: "
        + prompt[:400]
    )
    plan = {}
    try:
        raw = await gemini_generate(
            [{"role": "user", "parts": [{"text": plan_prompt}]}],
            max_tokens=200,
            chat_id=None,
        )
        plan = _extract_json(raw) or {}
    except Exception:
        plan = {}
    txt = str(plan.get("text") or "").strip()
    scene = str(plan.get("scene") or "").strip()
    if not txt or not _AR_RE.search(txt) or len(txt) > 60:
        return False
    if not scene or _AR_RE.search(scene):
        scene = "beautiful scenic landscape background, no text, highly detailed"
    data = await make_image(scene, aspect="1:1")
    try:
        await _ensure_pdf_font()
    except Exception:
        pass
    try:
        raqm = features.check("raqm")
        engine = ImageFont.Layout.RAQM if raqm else ImageFont.Layout.BASIC
        img = Image.open(_io.BytesIO(data)).convert("RGB")
        W, H = img.size
        d = ImageDraw.Draw(img)
        shaped = text_image._ar_shape(txt)
        size = int(H * (0.22 if len(txt) <= 12 else 0.14))
        font = None
        for path in (PDF_BOLD_PATH, PDF_FONT_PATH, "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
            try:
                font = ImageFont.truetype(path, size, layout_engine=engine)
                break
            except Exception:
                continue
        if font is None:
            return False
        while size > 30 and d.textlength(shaped, font=font) > W * 0.86:
            size -= 8
            font = font.font_variant(size=size)
        from PIL import ImageFilter

        cy = int(H * 0.42)
        mask = Image.new("L", (W, H), 0)
        md = ImageDraw.Draw(mask)
        md.text((W // 2, cy), shaped, font=font, fill=255, anchor="mm")
        bbox = mask.getbbox() or (0, 0, W, H)
        # warm outer glow
        glow = mask.filter(ImageFilter.GaussianBlur(max(10, size // 7)))
        glow_layer = Image.new("RGB", (W, H), (255, 214, 140))
        img = Image.composite(glow_layer, img, glow.point(lambda v: int(v * 0.55)))
        # soft dark shadow
        shade = mask.filter(ImageFilter.GaussianBlur(max(4, size // 24)))
        shadow = Image.new("RGB", (W, H), (10, 16, 26))
        img.paste(shadow, (0, int(size * 0.05)), shade.point(lambda v: int(v * 0.65)))
        # vertical gold gradient
        grad = Image.new("RGB", (W, H), (0, 0, 0))
        gd = ImageDraw.Draw(grad)
        top = max(0, bbox[1] - 4)
        bot = min(H, bbox[3] + 4)
        span = max(1, bot - top)
        for yy in range(top, bot):
            f = (yy - top) / span
            r = int(255 - 46 * f)
            g = int(238 - 80 * f)
            b = int(176 - 90 * f)
            gd.line([(0, yy), (W, yy)], fill=(r, g, b))
        img = Image.composite(grad, img, mask)
        buf = _io.BytesIO()
        img.save(buf, "PNG")
        await msg.reply_photo(photo=buf.getvalue(), caption=f"🎨 {prompt[:200]}")
        return True
    except Exception as e:
        log.warning("arabic overlay failed: %s", e)
        return False


async def make_image(prompt: str, aspect: str = "1:1") -> bytes:
    prompt = await to_english(prompt)
    if "highly detailed" not in prompt:
        prompt += ", highly detailed, sharp focus, clean composition, best quality"
    providers = []
    if CF_ACCOUNT_ID and CF_API_TOKEN:
        providers.append(("cloudflare", cf_image))
    if TOGETHER_API_KEY:
        providers.append(("together", together_image))
    if HF_TOKEN:
        providers.append(("huggingface", hf_image))
    if GEMINI_IMAGE_MODEL:
        providers.append(("gemini", gemini_image))
    providers.append(("pollinations", pollinations_image))
    last_error = None
    for name, fn in providers:
        try:
            if name == "pollinations":
                return await fn(prompt, aspect=aspect)
            return await fn(prompt)
        except Exception as e:
            last_error = e
            log.warning("image provider %s failed: %s", name, e)
    raise GeminiError(f"كل خدمات الصور مشغولة هسه، جرّب بعد شوية. {last_error}".strip())


# --------------------------------------------------------------------------
# text to speech (voice out)
# --------------------------------------------------------------------------

TTS_LANGS = {"ar", "en", "fr", "tr", "de", "es", "ru", "fa", "id", "ur"}


async def tts_mp3(text: str, lang: str = "ar") -> bytes:
    """Free Google Translate voice: short chunks joined into one mp3."""
    chunks: list[str] = []
    cur = ""
    for word in (text or "").split():
        if len(cur) + len(word) + 1 > 170:
            chunks.append(cur)
            cur = word
        else:
            cur = (cur + " " + word).strip()
    if cur:
        chunks.append(cur)
    chunks = chunks[:8]
    if not chunks:
        raise GeminiError("ما أكو نص")
    out = b""
    async with httpx.AsyncClient(timeout=60) as client:
        for part in chunks:
            url = (
                "https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&tl="
                + lang
                + "&q="
                + urllib.parse.quote(part[:200])
            )
            r = await client.get(
                url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
            )
            if r.status_code != 200 or not r.content:
                raise GeminiError(f"خدمة الصوت ردّت ({r.status_code})")
            out += r.content
    return out


# --------------------------------------------------------------------------
# file text and documents
# --------------------------------------------------------------------------

def _decode_bytes(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1256", "latin-1"):
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("utf-8", errors="ignore")


def _pptx_text(data: bytes) -> str:
    out = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = [n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)]
            names.sort(key=lambda n: int(re.search(r"(\d+)", n).group(1)))
            for n in names:
                xml = z.read(n).decode("utf-8", "ignore")
                xml = re.sub(r"</a:p>", "\n", xml)
                import html as _html

                txt = _html.unescape(re.sub(r"<[^>]+>", "", xml)).strip()
                if txt:
                    out.append(txt)
    except Exception:
        return ""
    return "\n\n".join(out)


def _xlsx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            shared = []
            if "xl/sharedStrings.xml" in z.namelist():
                sx = z.read("xl/sharedStrings.xml").decode("utf-8", "ignore")
                for si in re.findall(r"<si>(.*?)</si>", sx, re.S):
                    import html as _html

                    shared.append(_html.unescape(re.sub(r"<[^>]+>", "", si)))
            out = []
            sheets = [n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)]
            sheets.sort()
            for n in sheets:
                sx = z.read(n).decode("utf-8", "ignore")
                for row in re.findall(r"<row[^>]*>(.*?)</row>", sx, re.S):
                    cells = []
                    for attrs, inner in re.findall(r"<c\b([^>]*)>(.*?)</c>", row, re.S):
                        v = re.search(r"<v>(.*?)</v>", inner)
                        isx = re.search(r"<is>(.*?)</is>", inner)
                        val = ""
                        if isx:
                            val = re.sub(r"<[^>]+>", "", isx.group(1))
                        elif v:
                            val = v.group(1)
                            if 't="s"' in attrs:
                                try:
                                    val = shared[int(val)]
                                except Exception:
                                    pass
                        cells.append(val.strip())
                    if any(cells):
                        out.append(" | ".join(cells))
            return "\n".join(out)
    except Exception:
        return ""


def extract_text(filename: str, data: bytes) -> str:
    name = (filename or "").lower()
    if name.endswith(".pdf") or data[:4] == b"%PDF":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages = [(p.extract_text() or "") for p in reader.pages]
        return repair_mojibake("\n".join(pages).strip())
    if name.endswith(".docx"):
        from docx import Document

        doc = Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return repair_mojibake("\n".join(parts).strip())
    if name.endswith(".pptx"):
        return repair_mojibake(_pptx_text(data).strip())
    if name.endswith(".xlsx"):
        return repair_mojibake(_xlsx_text(data).strip())
    return repair_mojibake(_decode_bytes(data).strip())


_GLYPH_MAP = str.maketrans({
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-",
    "\u2212": "-", "\u2190": "<-", "\u2192": "->", "\u2194": "<->",
    "\u27f5": "<-", "\u27f6": "->", "\u25a1": "-", "\u25aa": "•", "\u25cf": "•",
})


def clean_glyphs(text: str) -> str:
    text = (text or "").translate(_GLYPH_MAP)
    text = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufe0e\ufe0f\ufffd]", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF]", "", text)
    return text


def clean_markdown(line: str) -> str:
    line = clean_glyphs(line)
    line = line.replace("**", "").replace("__", "").replace("`", "")
    if line.strip() in ("*", "***", "___", "---"):
        return ""
    line = re.sub(r"^(\s*)[*\-]\s+", r"\1• ", line)
    line = re.sub(r"^\s*#+\s*", "", line)
    if "$" in line:
        line = line.replace("$", "")
        line = re.sub(r"\\[a-zA-Z]+\{([^{}]*)\}", r"\1", line)
        line = re.sub(r"\\[a-zA-Z]+", "", line)
        line = re.sub(r"\s{2,}", " ", line)
    return line.rstrip()


def clean_answer_key(text: str) -> str:
    marker = "نموذج الأجوبة"
    idx = text.find(marker)
    if idx == -1:
        return text
    head = text[:idx]
    lines = text[idx:].splitlines()
    out = [lines[0]]
    in_essay = False
    for ln in lines[1:]:
        st = ln.strip()
        if st.startswith("#") or any(k in st.lower() for k in ("مقالي", "essay", "short answer")):
            in_essay = True
            out.append(ln)
            continue
        if in_essay:
            out.append(ln)
            continue
        m = re.match(r"\s*(\d+)\s*[\.\)\-:]?\s*(.*)", ln)
        if not m:
            out.append(ln)
            continue
        rest = m.group(2).strip()
        if re.fullmatch(rf"[\(\[]?([{_AR_OPT}A-D])[\)\]\.\-:]?", rest, re.I):
            ch = re.search(rf"([{_AR_OPT}A-D])", rest, re.I).group(1)
            out.append(f"{m.group(1)}. {ch.upper() if ch.isascii() else ch}")
            continue
        ml = re.match(r"^[\(\[]?([A-D])[\)\]\.\-:\s]+", rest)
        if ml and len(rest) <= 120:
            out.append(f"{m.group(1)}. {ml.group(1)}")
            continue
        ma = re.match(rf"^[\(\[]?([{_AR_OPT}])[\)\]\.\-:\s]+", rest)
        if ma and len(rest) <= 120:
            out.append(f"{m.group(1)}. {ma.group(1)}")
            continue
        out.append(ln)
    return head + "\n".join(out) + "\n"


def strip_bilingual_options(text: str) -> str:
    """Remove Arabic translation lines that follow English A)/B)/C)/D) options."""
    out = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        if re.match(r"^\s*[A-D][\)\.]", line) and i + 1 < len(lines):
            nxt = lines[i + 1].strip()
            if (
                nxt
                and not nxt.startswith("#")
                and re.search(r"[\u0600-\u06FF]", nxt)
                and not re.search(r"[A-Za-z]", nxt)
                and not re.match(r"^\d+[\.\)]", nxt)
            ):
                i += 2
                continue
        i += 1
    return "\n".join(out)


def strip_md(text: str) -> str:
    return "\n".join(clean_markdown(l) for l in (text or "").splitlines())


def _is_table_line(line: str) -> bool:
    t = clean_markdown(line).strip()
    return t.count("|") >= 2 and not t.startswith("#") and not t.startswith("•")


def _split_table_row(line: str) -> list[str]:
    t = line.strip()
    if t.startswith("|"):
        t = t[1:]
    if t.endswith("|"):
        t = t[:-1]
    return [c.strip() for c in t.split("|")]


def _is_sep_row(cells: list[str]) -> bool:
    if not cells:
        return False
    seen = False
    for c in cells:
        key = c.replace(" ", "")
        if not key:
            continue
        if not re.fullmatch(r":?-{2,}:?", key):
            return False
        seen = True
    return seen


DOCX_HEADING_COLORS = {
    1: (0x1F, 0x3A, 0x5F),
    2: (0x0E, 0x6B, 0x6B),
    3: (0x5B, 0x3A, 0x8E),
}


def build_docx(notes: str) -> str:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    try:
        doc.styles["Normal"].font.name = "Arial"
        doc.styles["Normal"].font.size = Pt(12)
    except Exception:
        pass
    try:
        from docx.oxml.ns import qn
    except Exception:
        qn = None

    def _rtl_para(para) -> None:
        if qn is None:
            return
        try:
            pPr = para._p.get_or_add_pPr()
            if pPr.find(qn("w:bidi")) is None:
                pPr.append(pPr.makeelement(qn("w:bidi"), {}))
            for run in para.runs:
                rPr = run._element.get_or_add_rPr()
                rf = rPr.find(qn("w:rFonts"))
                if rf is None:
                    rf = rPr.makeelement(qn("w:rFonts"), {})
                    rPr.append(rf)
                rf.set(qn("w:cs"), "Arial")
                rf.set(qn("w:szCs"), "24")
        except Exception:
            pass

    def _is_ar(text: str) -> bool:
        return bool(re.search(r"[\u0600-\u06FF]", text or ""))

    lines = notes.splitlines()
    i = 0
    while i < len(lines):
        line = clean_markdown(lines[i])
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if _is_table_line(lines[i]):
            rows: list[list[str]] = []
            j = i
            while j < len(lines) and _is_table_line(lines[j]):
                cells = _split_table_row(clean_markdown(lines[j]))
                if not _is_sep_row(cells):
                    rows.append(cells)
                j += 1
            if rows:
                ncol = max(len(r) for r in rows)
                table = doc.add_table(rows=0, cols=ncol)
                try:
                    table.style = "Light Grid Accent 1"
                except Exception:
                    pass
                if rows and sum(1 for r0 in rows for c0 in r0 if _is_ar(c0)) > sum(
                    1 for r0 in rows for c0 in r0 if not _is_ar(c0) and c0.strip()
                ):
                    try:
                        table._tbl.tblPr.append(table._tbl.tblPr.makeelement(qn("w:bidiVisual"), {}))
                    except Exception:
                        pass
                for ri, row in enumerate(rows):
                    cs = table.add_row().cells
                    for ci in range(ncol):
                        val = row[ci] if ci < len(row) else ""
                        cs[ci].text = val
                        for para in cs[ci].paragraphs:
                            if _is_ar(val):
                                para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                                _rtl_para(para)
                            elif val.strip():
                                para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
                        if ri == 0:
                            for para in cs[ci].paragraphs:
                                for run in para.runs:
                                    run.bold = True
            i = j
            continue
        if line.startswith("#"):
            level = min(len(line) - len(line.lstrip("#")), 3)
            text = line.lstrip("#").strip()
            doc.add_heading(text, level=level)
            para = doc.paragraphs[-1]
            if _is_ar(text):
                para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                _rtl_para(para)
            else:
                para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
            rgb = DOCX_HEADING_COLORS.get(level)
            if rgb:
                for run in para.runs:
                    run.font.color.rgb = RGBColor(*rgb)
        else:
            indent = len(line) - len(line.lstrip(" "))
            para = doc.add_paragraph(line.strip())
            if _is_ar(line):
                para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                _rtl_para(para)
            else:
                para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
            head_s = line.strip()
            if re.match(r"^\d+\s*[\.\)]", head_s) or re.match(
                r"^(?:[A-C]|[أإابج])[\]\)\.]", head_s
            ):
                try:
                    para.paragraph_format.keep_with_next = True
                except Exception:
                    pass
            if indent:
                try:
                    para.paragraph_format.left_indent = Cm(min(indent, 10) * 0.4)
                except Exception:
                    pass
        i += 1
    fd, path = tempfile.mkstemp(suffix=".docx")
    os.close(fd)
    doc.save(path)
    return path


PDF_FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/amiri/Amiri-Regular.ttf"
PDF_FONT_PATH = "/tmp/Amiri-Regular.ttf"
PDF_FONT_URLS = [
    PDF_FONT_URL,
    "https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/amiri/Amiri-Regular.ttf",
    "https://github.com/google/fonts/raw/main/ofl/amiri/Amiri-Regular.ttf",
]
PDF_BOLD_PATH = "/tmp/Amiri-Bold.ttf"


async def _fetch_font(path: str, urls: list[str]) -> bool:
    if os.path.exists(path) and os.path.getsize(path) > 10000:
        return True
    for url in urls:
        for attempt in range(2):
            try:
                async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
                    r = await client.get(url)
                if r.status_code == 200 and r.content and len(r.content) > 10000:
                    with open(path, "wb") as fh:
                        fh.write(r.content)
                    return True
            except Exception:
                log.warning("pdf font download failed (%s)", url, exc_info=True)
                await asyncio.sleep(2)
    return False


async def _ensure_pdf_font() -> bool:
    return await _fetch_font(PDF_FONT_PATH, PDF_FONT_URLS)


async def _ensure_pdf_bold() -> bool:
    return await _fetch_font(
        PDF_BOLD_PATH, [u.replace("Amiri-Regular.ttf", "Amiri-Bold.ttf") for u in PDF_FONT_URLS]
    )


def rtl_markup(text: str, style, width: float) -> str:
    """Wrap in logical order first, then reshape/reorder each line separately."""
    def esc(s: str) -> str:
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        from reportlab.pdfbase.pdfmetrics import stringWidth
    except ImportError:
        return esc(text)
    if not re.search(r"[\u0600-\u06FF]", text):
        return esc(text)

    def visual(s: str) -> str:
        return get_display(arabic_reshaper.reshape(s), base_dir="R")

    lines: list[str] = []
    cur = ""
    for word in text.split():
        cand = f"{cur} {word}" if cur else word
        if cur and stringWidth(visual(cand), style.fontName, style.fontSize) > width:
            lines.append(cur)
            cur = word
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return "<br/>".join(esc(visual(x)) for x in lines)


async def build_pdf(notes: str) -> str:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    ok = await _ensure_pdf_font()
    if ok:
        pdfmetrics.registerFont(TTFont("Amiri", PDF_FONT_PATH))

    def shape(s: str) -> str:
        try:
            import arabic_reshaper
            from bidi.algorithm import get_display

            return get_display(arabic_reshaper.reshape(s))
        except Exception:
            return s

    def esc(s: str) -> str:
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    font = "Amiri" if ok else "Helvetica"
    styles = getSampleStyleSheet()
    heading = ParagraphStyle(
        "h", parent=styles["Heading2"], fontName=font, alignment=2, fontSize=15,
        leading=22, textColor=colors.HexColor("#1F3A5F"),
    )
    heading2 = ParagraphStyle(
        "h2", parent=styles["Heading3"], fontName=font, alignment=2, fontSize=13,
        leading=20, textColor=colors.HexColor("#0E6B6B"),
    )
    body = ParagraphStyle(
        "b", parent=styles["BodyText"], fontName=font, alignment=2, fontSize=12, leading=20
    )
    cell = ParagraphStyle(
        "c", parent=styles["BodyText"], fontName=font, alignment=1, fontSize=10.5, leading=16
    )
    cell_head = ParagraphStyle(
        "ch", parent=cell, textColor=colors.HexColor("#FFFFFF")
    )
    cell_l = ParagraphStyle("cl", parent=cell, alignment=0)
    cell_head_l = ParagraphStyle("chl", parent=cell_l, textColor=colors.HexColor("#FFFFFF"))
    heading_l = ParagraphStyle("hl", parent=heading, alignment=0)
    heading2_l = ParagraphStyle("h2l", parent=heading2, alignment=0)
    body_l = ParagraphStyle("bl", parent=body, alignment=0)
    W = A4[0] - 4 * cm - 12
    story = []
    lines = notes.splitlines()
    i = 0
    while i < len(lines):
        line = clean_markdown(lines[i]).strip()
        if not line:
            i += 1
            continue
        if _is_table_line(lines[i]):
            rows: list[list[str]] = []
            j = i
            while j < len(lines) and _is_table_line(lines[j]):
                cells = _split_table_row(clean_markdown(lines[j]))
                if not _is_sep_row(cells):
                    rows.append(cells)
                j += 1
            if rows:
                ncol = max(len(r) for r in rows)
                data = []
                for ri, r in enumerate(rows):
                    row_cells = []
                    for c in range(ncol):
                        val = r[c] if c < len(r) else ""
                        if val and re.search(r"[\u0600-\u06FF]", val):
                            st = cell_head if ri == 0 else cell
                            row_cells.append(Paragraph(rtl_markup(val, st, W / ncol - 16), st))
                        elif val:
                            stl = cell_head_l if ri == 0 else cell_l
                            row_cells.append(Paragraph(esc(val), stl))
                        else:
                            row_cells.append("")
                    data.append(row_cells)
                tbl = Table(data, colWidths=[W / ncol] * ncol, repeatRows=1)
                tbl.setStyle(
                    TableStyle(
                        [
                            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#9AA7B4")),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("TOPPADDING", (0, 0), (-1, -1), 4),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ]
                    )
                )
                story.append(tbl)
                story.append(Spacer(1, 8))
            i = j
            continue
        if line.startswith("#"):
            lvl = min(len(line) - len(line.lstrip("#")), 3)
            ht = line.lstrip("#").strip()
            if re.search(r"[\u0600-\u06FF]", ht):
                hs = heading if lvl == 1 else heading2
                story.append(Paragraph(rtl_markup(ht, hs, W - 14), hs))
            else:
                hs = heading_l if lvl == 1 else heading2_l
                story.append(Paragraph(esc(ht), hs))
        else:
            if re.search(r"[\u0600-\u06FF]", line):
                safe = rtl_markup(line, body, W - 14)
                story.append(Paragraph(safe, body))
            else:
                story.append(Paragraph(esc(line), body_l))
        story.append(Spacer(1, 4))
        i += 1
    fd, path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    doc = SimpleDocTemplate(path, pagesize=A4, rightMargin=2 * cm, leftMargin=2 * cm)
    async with PDF_LOCK:
        await asyncio.to_thread(doc.build, story or [Spacer(1, 10)])
    return path


async def build_pdf_pro(notes: str, title: str = "") -> str:
    """Styled PDF: cover page, clickable-looking index with page numbers, page numbers, bold Amiri."""
    try:
        return await _build_pdf_pro(notes, title)
    except Exception:
        log.warning("build_pdf_pro failed, falling back", exc_info=True)
        return await build_pdf(notes)


async def _build_pdf_pro(notes: str, title: str = "") -> str:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )
    from reportlab.platypus.tableofcontents import TableOfContents

    ok = await _ensure_pdf_font()
    okb = await _ensure_pdf_bold()
    font = "Amiri" if ok else "Helvetica"
    bold = "AmiriB" if okb else font
    if ok:
        pdfmetrics.registerFont(TTFont("Amiri", PDF_FONT_PATH))
    if okb:
        pdfmetrics.registerFont(TTFont("AmiriB", PDF_BOLD_PATH))

    def shape(s: str) -> str:
        try:
            import arabic_reshaper
            from bidi.algorithm import get_display

            return get_display(arabic_reshaper.reshape(s))
        except Exception:
            return s

    def esc(s: str) -> str:
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    styles = getSampleStyleSheet()
    cover_title = ParagraphStyle(
        "ctitle", parent=styles["Title"], fontName=bold, alignment=1, fontSize=28,
        leading=38, textColor=colors.HexColor("#17365D"),
    )
    cover_sub = ParagraphStyle(
        "csub", parent=styles["Normal"], fontName=font, alignment=1, fontSize=14,
        leading=22, textColor=colors.HexColor("#0F6B78"),
    )
    cover_date = ParagraphStyle(
        "cdate", parent=styles["Normal"], fontName=font, alignment=1, fontSize=11,
        leading=18, textColor=colors.HexColor("#666666"),
    )
    h1 = ParagraphStyle(
        "ph1", parent=styles["Heading2"], fontName=bold, alignment=2, fontSize=17,
        leading=26, textColor=colors.HexColor("#1F3A5F"), spaceBefore=8, spaceAfter=4,
    )
    h2 = ParagraphStyle(
        "ph2", parent=styles["Heading3"], fontName=bold, alignment=2, fontSize=14,
        leading=22, textColor=colors.HexColor("#0E6B6B"), spaceBefore=4,
    )
    h3 = ParagraphStyle(
        "ph3", parent=styles["Heading4"], fontName=bold, alignment=2, fontSize=12.5,
        leading=20, textColor=colors.HexColor("#5B3A8E"),
    )
    body = ParagraphStyle(
        "pb", parent=styles["BodyText"], fontName=font, alignment=2, fontSize=12,
        leading=21, spaceAfter=3,
    )
    bullet = ParagraphStyle("pbl", parent=body, rightIndent=0, leftIndent=8)
    body_ltr = ParagraphStyle("pbltr", parent=body, alignment=0, leftIndent=0, rightIndent=8)
    bullet_ltr = ParagraphStyle("pblltr", parent=bullet, alignment=0)
    h1_ltr = ParagraphStyle("ph1ltr", parent=h1, alignment=0)
    h2_ltr = ParagraphStyle("ph2ltr", parent=h2, alignment=0)
    h3_ltr = ParagraphStyle("ph3ltr", parent=h3, alignment=0)
    cell = ParagraphStyle(
        "pc", parent=styles["BodyText"], fontName=font, alignment=1, fontSize=10.5, leading=16
    )
    cell_head = ParagraphStyle("pch", parent=cell, fontName=bold, textColor=colors.HexColor("#FFFFFF"))
    cell_l = ParagraphStyle("pcl", parent=cell, alignment=0)
    cell_head_l = ParagraphStyle("pchl", parent=cell_l, fontName=bold, textColor=colors.HexColor("#FFFFFF"))
    toc_title = ParagraphStyle(
        "tocT", parent=h1, alignment=1, fontSize=20, leading=28, spaceAfter=12
    )
    toc1 = ParagraphStyle(
        "toc1", fontName=bold, fontSize=12, leading=20, alignment=2, textColor=colors.HexColor("#1F3A5F")
    )
    toc2 = ParagraphStyle(
        "toc2", fontName=font, fontSize=11, leading=18, alignment=2, rightIndent=14,
        textColor=colors.HexColor("#333333"),
    )
    toc3 = ParagraphStyle(
        "toc3", parent=toc2, fontSize=10.5, rightIndent=26, textColor=colors.HexColor("#555555")
    )

    def _short_title(txt: str) -> str:
        txt = (txt or "").strip()
        if len(txt) <= 70:
            return txt
        cut = txt[:70].rsplit(" ", 1)[0].strip()
        return cut or txt[:70]

    doc_title = (title or "").strip()
    if not doc_title:
        head = ""
        for ln in notes.splitlines():
            cl = clean_markdown(ln).strip()
            if cl.startswith("#"):
                head = cl.lstrip("#").strip()
                break
        if head:
            doc_title = head
        else:
            for ln in notes.splitlines():
                s = clean_markdown(ln).strip().lstrip("#").strip()
                if s:
                    doc_title = s
                    break
    doc_title = _short_title(doc_title) or "ملخص"

    W = A4[0] - 3.8 * cm - 12
    story: list = []
    story.append(Spacer(1, 6 * cm))
    story.append(Paragraph(rtl_markup(doc_title, cover_title, W - 14), cover_title))
    story.append(Spacer(1, 0.8 * cm))
    story.append(Paragraph(shape(esc("ملزمة دراسية • AI ADM")) if ok else "AI ADM", cover_sub))
    story.append(Spacer(1, 0.3 * cm))
    story.append(Paragraph(time.strftime("%Y-%m-%d"), cover_date))
    story.append(PageBreak())

    toc = TableOfContents()
    toc.levelStyles = [toc1, toc2, toc3]
    try:
        toc.dotsMinLevel = 0
    except Exception:
        pass
    story.append(Paragraph(shape(esc("الفهرس")) if ok else "الفهرس", toc_title))
    story.append(toc)
    story.append(PageBreak())

    lines = notes.splitlines()
    i = 0
    while i < len(lines):
        line = clean_markdown(lines[i]).strip()
        if not line:
            i += 1
            continue
        if _is_table_line(lines[i]):
            rows: list[list[str]] = []
            j = i
            while j < len(lines) and _is_table_line(lines[j]):
                cells = _split_table_row(clean_markdown(lines[j]))
                if not _is_sep_row(cells):
                    rows.append(cells)
                j += 1
            if rows:
                ncol = max(len(r) for r in rows)
                data = []
                for ri, r in enumerate(rows):
                    row_cells = []
                    for c in range(ncol):
                        val = r[c] if c < len(r) and r[c] else ""
                        if re.search(r"[\u0600-\u06FF]", val):
                            st_c = cell_head if ri == 0 else cell
                            row_cells.append(Paragraph(rtl_markup(val, st_c, W / ncol - 16), st_c))
                        else:
                            st_c = cell_head_l if ri == 0 else cell_l
                            row_cells.append(Paragraph(esc(val), st_c))
                    data.append(row_cells)
                tbl = Table(data, colWidths=[W / ncol] * ncol, repeatRows=1)
                tbl.setStyle(TableStyle([
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#9AA7B4")),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]))
                story.append(tbl)
                story.append(Spacer(1, 8))
            i = j
            continue
        if line.startswith("#"):
            lvl = min(len(line) - len(line.lstrip("#")), 3)
            plain = esc(line.lstrip("#").strip())
            hs = {1: h1, 2: h2, 3: h3}[lvl]
            head_text = line.lstrip("#").strip()
            if re.search(r"[\u0600-\u06FF]", head_text):
                para = Paragraph(rtl_markup(head_text, hs, W - 14), hs)
            else:
                hsl = {1: h1_ltr, 2: h2_ltr, 3: h3_ltr}[lvl]
                para = Paragraph(esc(head_text), hsl)
            para._toc_text = esc(shape(line.lstrip("#").strip())) if ok else plain
            para._toc_level = lvl - 1
            story.append(para)
            story.append(Spacer(1, 2))
        else:
            is_bullet = line.startswith("•")
            if re.search(r"[\u0600-\u06FF]", line):
                stl = bullet if is_bullet else body
                safe = rtl_markup(line, stl, W - 24)
            else:
                stl = bullet_ltr if is_bullet else body_ltr
                safe = esc(line)
            story.append(Paragraph(safe, stl))
        i += 1

    class _TocDoc(SimpleDocTemplate):
        def afterFlowable(self, flowable) -> None:
            t = getattr(flowable, "_toc_text", None)
            if t:
                self.notify("TOCEntry", (getattr(flowable, "_toc_level", 0), str(t), self.page))

    def _pagenum(canv, doc) -> None:
        try:
            if doc.page == 1:
                return
            canv.saveState()
            canv.setFont("Helvetica", 9)
            canv.setFillColor(colors.HexColor("#666666"))
            canv.drawCentredString(A4[0] / 2, 1.1 * cm, str(doc.page))
            canv.restoreState()
        except Exception:
            pass

    fd, path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    doc = _TocDoc(
        path, pagesize=A4, rightMargin=1.9 * cm, leftMargin=1.9 * cm,
        topMargin=1.7 * cm, bottomMargin=1.8 * cm,
    )
    async with PDF_LOCK:
        await asyncio.to_thread(
            doc.multiBuild, story or [Spacer(1, 10)], onFirstPage=_pagenum, onLaterPages=_pagenum
        )
    return path


# --------------------------------------------------------------------------
# telegram helpers
# --------------------------------------------------------------------------

def allowed(update: Update) -> bool:
    user = update.effective_user
    if user is not None and is_banned(user.id):
        return False
    if not ALLOWED_USER_IDS:
        return True
    return user is not None and user.id in ALLOWED_USER_IDS


async def deny(update: Update) -> None:
    if update.effective_user is not None and is_banned(update.effective_user.id):
        return
    if update.message:
        await update.message.reply_text(
            f"هذا البوت خاص. رقم حسابك: {update.effective_user.id if update.effective_user else '؟'}"
        )


IMAGE_PREFIX_RE = re.compile(
    r"^\s*(?:img|image|picture|صوره|صورة)\s*[/:\-–—]?\s*", re.I
)

IMAGE_PHRASES = (
    "ارسم", "رسمة", "رسم لي", "سوي صورة", "سويلي صورة", "سو صورة", "سولي صورة",
    "اعمل صورة", "اعملي صورة", "اعمللي صورة", "اعمل لي صورة", "صمم صورة", "صمملي صورة",
    "صمم لي صورة", "ولد صورة", "ولّد صورة", "وليد صورة", "توليد صورة", "صور لي", "صورلي",
    "اعطني صورة", "عطني صورة", "اريد صورة", "أريد صورة", "ابي صورة", "أبي صورة",
    "ابغا صورة", "ابغى صورة", "أنشأ صورة", "أنشئ صورة", "أنشا صورة", "انشئ صورة",
    "انشا صورة", "انشاء صورة", "إنشاء صورة", "أنشأ لي صورة", "أنشئ لي صورة",
    "انشئ لي صورة", "انشألي صورة", "انشئلي صورة", "أنشألي صورة", "اكتبلي صورة",
    "اصنع صورة", "اصنعلي صورة", "اصنع لي صورة", "اعمل لي رسمة", "ارسملي", "ارسم لي",
    "draw", "generate an image", "generate image", "create an image", "create image",
    "make an image", "make image", "image of", "picture of", "paint",
)

IMAGE_VERBS = (
    "أنشئ", "انشئ", "تنشئ", "أنشأ", "انشأ", "تنشأ", "ترسم", "ارسم", "رسم",
    "تصمم", "صمم", "تصنع", "اصنع", "تسوي", "سوي", "تعمل", "اعمل", "تولد", "ولد",
    "ولّد", "تولّد", "تعطني", "اعطني", "عطني", "اريد", "أريد", "ابي", "أبي",
    "ابغى", "أبغى", "اصنعلي", "سويلي", "اعمللي", "هات", "جيب", "خلّي", "خلي",
)

IMAGE_NOUNS = ("صورة", "صوره", "رسمة", "رسمه", "صور", "رسم")

NOT_IMAGE_WORDS = (
    "ملخص", "لخص", "تلخيص", "اشرح", "فسر", "حلل", "امتحان", "اختبار", "mcq",
    "أسئلة", "اسئلة", "شرح", "قارن", "اشرحلي", "حل", "ترجم", "ملاحظات",
    "تتذكر", "تذكر", "تتذكرين", "تتذكري", "أنشئنا", "انشئنا", "سوينا",
    "شنو", "ليش", "شلون", "كاعد أكلك", "كاعد اكلك", "لا تنشئ", "لا تنشأ",
    "لا إلا", "لا الا", "ما طلبت",
)


# Words that carry no picture content when someone says "make a better one than this"
PROMPT_FILLER = re.compile(
    r"(?:^|\s)(?:تقدر|تقدرين|ممكن|لو\s*سمحت|يا\s*ريت|ياريت|بليز|please|can\s+you|"
    r"لو|تكدر|هلا|مرحبا|شنو|رايك|رأيك|"
    r"أفضل|افضل|أحسن|احسن|أحلى|احلى|أجمل|اجمل|أقوى|اقوى|أحسن|أحسن|"
    r"من|هاي|هذي|هذه|هذا|ذلك|منها|منه|لي|إلى|الى|بس|فقط|؟|\?)+(?=\s|$)",
    re.I,
)


def is_image_request(text: str) -> bool:
    t = (text or "").lower().strip()
    if not t:
        return False
    if "؟" in t or "?" in t:
        return False
    stripped = IMAGE_PREFIX_RE.sub("", t, count=1)
    if stripped != t and stripped:
        return True
    card = text_image.looks_like_text_card(t)
    if any(k in t for k in NOT_IMAGE_WORDS) and not (
        card and any(k in t for k in IMAGE_PHRASES)
    ):
        return False
    if any(k in t for k in IMAGE_PHRASES):
        return True
    return any(n in t for n in IMAGE_NOUNS) and any(v in t for v in IMAGE_VERBS)


# "انشئ لي" / "ممكن تسويلي صورة" at the start of a request
LEADING_REQUEST_RE = re.compile(
    r"^\s*(?:(?:تقدر|تقدرين|تكدر|ممكن|رجاء[اً]?|لو\s*سمحت)\s+)*"
    r"(?:(?:ت?(?:انشئ|أنشئ|انشأ|أنشأ|اعمل|سوي|ارسم|صمم|اصنع)ي?(?:\s*(?:لي|لنا))?)"
    r"|(?:ت?(?:ولد|ولّد)\s*(?:لي|لنا))"
    r"|انطيني|اعطيني|اعطني|عطني|اريد|أريد)(?=\s|$)"
    r"(?:\s+(?:لي|الي|إلي)(?=\s|$))?"
    r"(?:\s+(?:صورة|صوره|رسمة|رسمه)(?=\s|$))?"
)


def clean_image_prompt(text: str) -> str:
    """Leave only the descriptive part of an image request."""
    p = IMAGE_PREFIX_RE.sub("", text or "", count=1).strip()
    p = LEADING_REQUEST_RE.sub("", p, count=1).strip()
    low = p.lower()
    for ph in sorted(IMAGE_PHRASES, key=len, reverse=True):
        idx = low.find(ph)
        if idx != -1:
            p = (p[:idx] + " " + p[idx + len(ph):]).strip()
            low = p.lower()
    p = re.sub(
        r"(?:تقدر|تكدر|ممكن|يا\s*ريت|ياريت|لو\s*سمحت|بليز)?\s*"
        r"(?:تنشئ|تنشأ|أنشئ|انشئ|أنشأ|انشأ|ترسم|ارسم|تصمم|صمم|تصنع|اصنع|تسوي|سوي|"
        r"تعمل|اعمل|تولد|ولّد|تعطني|اعطني|عطني|تريد|اريد|أريد|ابي|أبي|ابغى)"
        r"\s*(?:لي|ليا|الي|إلي)?\s*"
        r"(?:صورة|صوره|صور|رسمة|رسمه|رسم)(?:\s|$|؟|\?)",
        " ",
        p,
    )
    p = PROMPT_FILLER.sub(" ", p)
    p = re.sub(r"\s+", " ", p).strip(" .،,؟?!")
    return p


async def describe_image_for_prompt(
    context: ContextTypes.DEFAULT_TYPE, file_id: str, chat_id: int, extra: str = ""
) -> str:
    tg_file = await context.bot.get_file(file_id)
    data = bytes(await tg_file.download_as_bytearray())
    b64 = base64.b64encode(data).decode("ascii")
    instruction = (
        "Describe this image in English in one detailed paragraph for an AI image generator: "
        "main subject, look, clothing, colors, pose, background, lighting and art style. "
        "Return only the description, with no extra words."
    )
    if extra:
        instruction += f" The user also wants: {extra}"
    parts = [
        {"inlineData": {"mimeType": "image/jpeg", "data": b64}},
        {"text": instruction},
    ]
    desc = await gemini_generate(
        [{"role": "user", "parts": parts}], max_tokens=500, chat_id=None
    )
    return (desc or "").strip()


async def reply_long(msg, text: str) -> None:
    text = text or ""
    if len(text) <= 3990:
        await msg.reply_text(text)
        return
    for i in range(0, len(text), 3990):
        part = text[i:i + 3990]
        if i:
            await asyncio.sleep(0.3)
        await msg.reply_text(part)


async def typing(context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> None:
    try:
        await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
    except Exception:
        pass


# --------------------------------------------------------------------------
# handlers
# --------------------------------------------------------------------------

START_PHOTO_URL = "https://adin199011-gif.github.io/ai-adm-bot/IMG-20261224-WA0008.jpeg"

WELCOME_TEXT = """🤖 AI ADM
مساعدك الدراسي على تلغرام — مجاني للطلاب

📚 شرح مبسّط لأي موضوع
📄 تلخيص ملفات PDF و Word بدقة
🎯 اختبارات MCQ وامتحانات تجريبية
💊 بطاقة دواء • حاسبة صيدلانية • مقارنة دوائين
🃏 بطاقات مراجعة وخطط دراسة
🎨 صور تعليمية ذكية
⏰ تذكيرات بمواعيدك

اكتب سؤالك مباشرة، أو اختر من الأقسام تحت 👇"""

BOT_DESCRIPTION = (
    "🤖 AI ADM — مساعدك الدراسي الذكي على تلغرام\n"
    "📚 شرح مبسّط لأي موضوع\n"
    "📄 تلخيص وملفات Word / PDF بالعربي والإنجليزي\n"
    "🎯 اختبارات MCQ وامتحانات تجريبية وبطاقات مراجعة\n"
    "💊 بطاقة دواء وحاسبة صيدلانية ومقارنة دوائين\n"
    "🎨 صور تعليمية و⏰ تذكيرات\n"
    "مجاني للطلاب."
)
BOT_SHORT_DESCRIPTION = "مساعدك الدراسي الذكي على تلغرام 📚"


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    payload = ((context.args or [""])[0] or "").strip().lower()
    if payload == "calc":
        PENDING[update.effective_chat.id] = "calc"
        await update.message.reply_text(CALC_USAGE)
        return
    start_map = {
        "quiz": cmd_quiz,
        "review": cmd_review,
        "plan": cmd_plan,
        "flashcards": cmd_flashcards,
        "exam": cmd_exam,
        "file": cmd_file,
        "pdf": cmd_pdf,
        "help": cmd_help,
        "drug": cmd_drug,
        "compare": cmd_compare,
        "think": cmd_think,
    }
    handler = start_map.get(payload)
    if handler is not None and handler is not cmd_help:
        context.args = []
        await handler(update, context)
        return
    try:
        await update.message.reply_photo(
            photo=START_PHOTO_URL, caption=WELCOME_TEXT, reply_markup=SECTION_KB
        )
    except Exception:
        await update.message.reply_text(WELCOME_TEXT, reply_markup=SECTION_KB)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    await update.message.reply_text(HELP_TEXT, reply_markup=SECTION_KB)


async def cmd_usage(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    if not ADMIN_ID or update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("هذا الأمر للمدير فقط.")
        return
    conn = _db()
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS usage (user_id INTEGER NOT NULL, day TEXT NOT NULL, "
            "kind TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (user_id, day, kind))"
        )
        rows = conn.execute(
            "SELECT day, kind, SUM(n) FROM usage GROUP BY day, kind ORDER BY day DESC LIMIT 60"
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        await update.message.reply_text("ماكو استخدام مسجل بعد.")
        return
    by_day: dict = {}
    for day, kind, n in rows:
        by_day.setdefault(day, []).append(f"{kind}={n}")
    lines = ["📊 الاستخدام (آخر أيام):"]
    for day in sorted(by_day, reverse=True)[:7]:
        lines.append(f"• {day}: " + ", ".join(by_day[day]))
    await update.message.reply_text("\n".join(lines)[:3900])


_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")


def _to_float(txt: str):
    try:
        return float((txt or "").replace("٫", ".").translate(_AR_DIGITS))
    except Exception:
        return None


CALC_USAGE = (
    "🧮 حاسبة صيدلانية سريعة — اكتب الأرقام بهذا الترتيب:\n\n"
    "• الجرعة حسب الوزن: /calc dose 70 15\n"
    "  (الوزن 70 كغم × الجرعة 15 ملغ/كغم)\n"
    "• التخفيف: /calc dil 10 5 2\n"
    "  (C1=10% ، V1=5 مل ، C2=2% → يعطيك الحجم النهائي)\n"
    "• النسبة المئوية: /calc pct 5 100\n"
    "  (5 غم مذابة بـ100 مل)\n\n"
    "الأرقام العربية والمعدودة مقبولة."
)


async def cmd_calc(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    args = [a for a in (context.args or []) if a.strip()]
    if len(args) < 3:
        await msg.reply_text(CALC_USAGE)
        return
    kind = args[0].strip().lower()
    nums = [_to_float(a) for a in args[1:]]
    need = 3 if kind in ("dil", "تخفيف", "تخفيفي") else 2
    if len(nums) < need or any(n is None for n in nums[:need]):
        await msg.reply_text(CALC_USAGE)
        return
    bump_usage(update.effective_user.id, "calc")
    bad = [x for x in nums[:3] if x is None or x < 0]
    if kind in ("dose", "جرعة", "جرعه") and len(nums) > 2 and (nums[2] is None or nums[2] < 0):
        bad.append(nums[2])
    if bad:
        await msg.reply_text("❌ الأرقام ما تنفع — لازم كل القيم موجبة.")
        return
    if kind in ("dose", "جرعة", "جرعه"):
        w, d = nums[0], nums[1]
        if w == 0 or d == 0:
            await msg.reply_text("❌ الوزن والجرعة لازم يكونون أكبر من صفر.")
            return
        total = w * d
        out = f"💊 الجرعة: {w:g} كغم × {d:g} ملغ/كغم = {total:g} ملغ للجرعة الواحدة"
        if len(nums) > 2 and nums[2]:
            out += f"\n(إذا الجرعات باليوم {nums[2]:g}: المجموع اليومي {total * nums[2]:g} ملغ)"
        await msg.reply_text(out)
        return
    if kind in ("dil", "تخفيف", "تخفيفي"):
        c1, v1, c2 = nums[0], nums[1], nums[2]
        if c2 == 0 or c1 == 0 or v1 == 0:
            await msg.reply_text("❌ التركيز والحجم لازم يكونون أكبر من صفر.")
            return
        if c2 > c1:
            await msg.reply_text("❌ لا يمكن التخفيف إلى تركيز أعلى من التركيز الأصلي.")
            return
        v2 = c1 * v1 / c2
        add = v2 - v1
        await msg.reply_text(
            f"🧪 التخفيف: C1×V1 = C2×V2\n"
            f"{c1:g}% × {v1:g} مل = {c2:g}% × V2\n"
            f"الحجم النهائي V2 = {v2:g} مل\n"
            f"يعني تضيف مذيب {add:g} مل وتوصل الحجم إلى {v2:g} مل"
        )
        return
    if kind in ("pct", "نسبة", "نسبه"):
        mass, vol = nums[0], nums[1]
        if vol == 0:
            await msg.reply_text("الحجم لا يصير صفر.")
            return
        if mass == 0:
            await msg.reply_text("❌ الكتلة لازم تكون أكبر من صفر.")
            return
        pct = mass / vol * 100
        await msg.reply_text(
            f"📊 التركيز: ({mass:g} ÷ {vol:g}) × 100 = {pct:g}% (وزن/حجم)"
        )
        return
    await msg.reply_text(CALC_USAGE)


DRUG_PROMPT = (
    "أنت صيدلاني يكتب بطاقة مراجعة دواء لطالب صيدلة. عن الدواء التالي اكتب بالعربية، "
    "بنص عادي بسيط بدون أي رموز مثل ** أو # أو جداول ماركداون، بهذا الترتيب بالضبط:\n"
    "💊 الاسم العلمي:\n"
    "💊 المجموعة الدوائية:\n"
    "💊 آلية العمل (سطرين مختصرين):\n"
    "💊 الاستخدامات الأساسية (3-5 نقاط قصيرة):\n"
    "💊 أهم الأعراض الجانبية (3-5):\n"
    "💊 موانع الاستخدام (2-4):\n"
    "💊 أهم التداخلات الدوائية (2-4):\n"
    "إذا الاسم غير معروف أو مو دواء اذكر ذلك بصراحة ولا تخترع.\n\nالدواء: "
)


async def cmd_drug(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    name = " ".join(context.args or []).strip()
    if not name:
        await msg.reply_text(
            "💊 اكتب اسم الدواء بعد الأمر — مثال: /drug Paracetamol\n"
            "أو /drug ميتفورمين"
        )
        return
    key = "drug:" + name.lower()[:120]
    cached = gcache_get(key, "long", min_len=6)
    if cached:
        await msg.reply_text(cached + "\n\n🎓 للمراجعة والدراسة فقط")
        return
    await typing(context, msg.chat_id)
    try:
        out = await gemini_generate(
            [{"role": "user", "parts": [{"text": DRUG_PROMPT + name[:100]}]}],
            max_tokens=1200,
            chat_id=None,
        )
    except Exception as e:
        record_error("drug", str(e))
        await msg.reply_text(f"ما كدرت أطلع البطاقة: {e}")
        return
    out = _final_clean(out).strip()
    if len(out) < 40:
        await msg.reply_text("ما كدرت أطلع بطاقة موثوقة لهذا الاسم، جرب الاسم العلمي بالإنجليزية.")
        return
    gcache_put(key, "long", out, min_len=6)
    bump_usage(update.effective_user.id, "drug")
    await msg.reply_text(out[:3900] + "\n\n🎓 للمراجعة والدراسة فقط")


THINK_SYS = (
    "أنت مدرّس دقيق يحل المسائل خطوة بخطوة بنفس لغة سؤال الطالب. "
    "أظهر الخطوات بترتيب واضح، تحقق من وحدات القياس، واذكر الجواب النهائي بسطر منفصل. "
    "اكتب نصاً عادياً بسيطاً بدون أي رموز ماركداون أو LaTeX (بدون ** و # و $ و \\)."
)


async def cmd_think(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    q = " ".join(context.args or []).strip()
    if not q:
        await msg.reply_text(
            "🧠 اكتب السؤال بعد الأمر — مثال:\n"
            "/think كم مل من محلول 5% يلزم لتحضير 100 مل بتركيز 0.5%؟"
        )
        return
    await typing(context, msg.chat_id)
    try:
        draft = await gemini_generate(
            [{"role": "user", "parts": [{"text": q[:1500]}]}],
            system=THINK_SYS,
            max_tokens=1500,
            chat_id=None,
        )
        await msg.reply_text("🧠 راجعت الحل والنتيجة...")
        final = await gemini_generate(
            [{"role": "user", "parts": [{"text":
                "راجع الحل التالي لسؤال الطالب، وتأكد من الحساب والوحدات والمنطق، وصحح أي خطأ، "
                "ثم أعطني الحل النهائي الصحيح خطوة بخطوة دون ذكر أنك راجعت شيئاً.\n\n"
                + "السؤال: " + q[:800] + "\n\nالحل المبدئي:\n" + draft[:2000]}]}],
            system=THINK_SYS,
            max_tokens=1500,
            chat_id=None,
        )
    except Exception as e:
        record_error("think", str(e))
        await msg.reply_text(f"ما كدرت أفكر بهاي المسألة: {e}")
        return
    bump_usage(update.effective_user.id, "think")
    await _reply_chunks(msg, _final_clean(final)[:4000])


COMPARE_PROMPT = (
    "اعمل مقارنة بين شيئين لطالب صيدلة. أعد JSON فقط بهذا الشكل بلا أي شرح:\n"
    '{"headers":["وجه المقارنة","الاسم الأول","الاسم الثاني"],"rows":[[],[]]}\n'
    "اجعل 5-6 صفوف قصيرة: الفئة، آلية العمل، الاستخدام، أبرز الأعراض، موانع مهمة، ملاحظة. "
    "كل خلية 2-6 كلمات عربية. رد بصيغة JSON صحيحة فقط.\n\nالمقارنة: "
)


async def cmd_compare(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    raw = " ".join(context.args or []).strip()
    if not raw:
        await msg.reply_text(
            "⚖️ اكتب شيئين للمقارنة — مثال:\n/compare Paracetamol vs Ibuprofen"
        )
        return
    parts = re.split(r"\s+vs\.?\s+|\s+و\s+|\s+مقابل\s+|\s*مقارنة بين\s*", raw)
    parts = [p.strip() for p in parts if p.strip()]
    if len(parts) < 2:
        await msg.reply_text("اكتبها بهالشكل: /compare الأول vs الثاني")
        return
    a, b = parts[0][:60], parts[1][:60]
    await typing(context, msg.chat_id)
    try:
        out = await gemini_generate(
            [{"role": "user", "parts": [{"text": COMPARE_PROMPT + f"{a} vs {b}"}]}],
            max_tokens=600,
            chat_id=None,
        )
    except Exception as e:
        record_error("compare", str(e))
        await msg.reply_text(f"ما كدرت أسوي المقارنة: {e}")
        return
    data = None
    try:
        data = _extract_json(out)
    except Exception:
        data = None
    if not isinstance(data, dict) or not data.get("rows"):
        await msg.reply_text("ما كدرت أطلع المقارنة، جرب مرة ثانية.")
        return
    if len(data.get("headers", []) or []) < 3:
        data["headers"] = ["وجه المقارنة", a, b]
    if not str(data.get("footer") or "").strip():
        data["footer"] = "@DR_ADM_Bot"
    bump_usage(update.effective_user.id, "compare")
    await table_image.send_table_image(msg, data, caption=f"⚖️ مقارنة: {a} vs {b}")


async def cmd_memory(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    uid = update.effective_user.id
    rows = get_memory(uid, limit=50)
    if not rows:
        await update.message.reply_text(
            "ما عندي معلومات محفوظة عنك بعد. راح أتعلّم تلقائياً من محادثاتنا.\n"
            "لإضافة معلومة يدوياً: /remember أنا سنة ثالثة طب"
        )
        return
    labels = {"level": "📚 مستوى", "goal": "🎯 هدف", "weakness": "⚠️ ضعف",
              "exam_date": "📅 امتحان", "preference": "⭐ تفضيل"}
    lines = ["🧠 ما أتذكره عنك:"]
    for kind, fact in rows:
        lines.append(f"• {labels.get(kind, kind)}: {fact}")
    lines.append("\nلمسح الكل: /forget")
    await update.message.reply_text("\n".join(lines)[:3900])


async def cmd_remember(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    text = " ".join(context.args).strip()
    if not text:
        await update.message.reply_text("اكتب: /remember معلومة قصيرة عنك")
        return
    kind = "preference"
    low = text.lower()
    if any(k in low for k in ("امتحان", "اختبار", "موعد")):
        kind = "exam_date"
    elif any(k in low for k in ("ضعيف", "صعب", "ما افهم", "ما أفهم")):
        kind = "weakness"
    elif any(k in low for k in ("سنة", "صف", "مرحلة", "طالب")):
        kind = "level"
    elif any(k in low for k in ("اريد", "أريد", "هدف", "أجهز", "أحضر")):
        kind = "goal"
    save_memory(update.effective_user.id, kind, text)
    await update.message.reply_text("✅ حفظتها.")


async def cmd_forget(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    conn = _db()
    try:
        _mem_db(conn)
        conn.execute("DELETE FROM memory WHERE user_id = ?", (update.effective_user.id,))
        conn.commit()
    finally:
        conn.close()
    await update.message.reply_text("🧠 مسحت كل ما أتذكره عنك.")


async def cmd_model(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    chat_id = update.effective_chat.id
    cur = get_model_pref(chat_id)
    await update.message.reply_text(
        f"🤖 النموذج الحالي: {MODEL_NAMES.get(cur, MODEL_NAMES['auto'])}\nاختر النموذج:",
        reply_markup=model_kb(cur),
    )


async def cmd_length(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    chat_id = update.effective_chat.id
    arg = (context.args[0].strip().lower() if context.args else "")
    aliases = {
        "short": "short", "قصير": "short", "ق": "short",
        "normal": "normal", "عادي": "normal", "طبيعي": "normal",
        "detailed": "detailed", "مفصل": "detailed", "تفصيلي": "detailed",
    }
    if not arg:
        cur = get_length_pref(chat_id)
        await update.message.reply_text(
            f"✍️ طول الرد الحالي: {LENGTH_NAMES[cur]}\n"
            "غيّره: /length short أو /length normal أو /length detailed"
        )
        return
    choice = aliases.get(arg)
    if not choice:
        await update.message.reply_text(
            "ما فهمت. اكتب: /length short أو /length normal أو /length detailed"
        )
        return
    set_length_pref(chat_id, choice)
    await update.message.reply_text(f"✅ صار طول الرد: {LENGTH_NAMES[choice]}")


async def cmd_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(str(update.effective_user.id))


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        await update.message.reply_text("هذا الأمر للمالك فقط.")
        return
    await asyncio.to_thread(vacuum_db)
    await update.message.reply_text(stats_text())


async def cmd_users(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        await update.message.reply_text("هذا الأمر للمالك فقط.")
        return
    await update.message.reply_text(users_text()[:3900])


async def cmd_chat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        await update.message.reply_text("هذا الأمر للمالك فقط.")
        return
    await update.message.reply_text(chat_log_text(" ".join(context.args)))


async def cmd_progress(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    uid = update.effective_user.id
    await update.message.reply_text(progress_text(uid))


async def cmd_logs(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        await update.message.reply_text("هذا الأمر للمالك فقط.")
        return
    await update.message.reply_text(errors_text())


async def cmd_topics(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        await update.message.reply_text("هذا الأمر للمالك فقط.")
        return
    await update.message.reply_text(topics_text())


async def cmd_ban(update: Update, context: ContextTypes.DEFAULT_TYPE, unban: bool = False) -> None:
    if not is_admin(update):
        await update.message.reply_text("هذا الأمر للمالك فقط.")
        return
    msg = update.message
    target = None
    if msg.reply_to_message and msg.reply_to_message.from_user:
        target = msg.reply_to_message.from_user.id
    elif context.args and context.args[0].lstrip("-").isdigit():
        target = int(context.args[0])
    if not target:
        await msg.reply_text(
            "رُد على رسالة الشخص بـ /ban أو اكتب /ban رقم حسابه — وكذلك /unban"
        )
        return
    set_ban(target, not unban)
    if unban:
        await msg.reply_text(f"انفك الحظر عن {target} ✅")
    else:
        await msg.reply_text(f"انحظر {target} ✅")


async def cmd_unban(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await cmd_ban(update, context, unban=True)


async def cmd_poll(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    raw = " ".join(context.args).strip()
    parts = [p.strip() for p in re.split(r"[|؛]|\n", raw) if p.strip()]
    if len(parts) < 3:
        await msg.reply_text(
            "اكتب: /poll السؤال | الخيار الأول | الخيار الثاني\n"
            "مثال: /poll أي مادة نراجع أول؟ | رياضيات | فيزياء | كيمياء"
        )
        return
    question = parts[0][:300]
    options = [p[:100] for p in parts[1:11]]
    try:
        await context.bot.send_poll(
            chat_id=msg.chat_id, question=question, options=options, is_anonymous=False
        )
    except Exception as e:
        record_error("poll", str(e))
        await msg.reply_text(f"ما كدرت أسوي الاستفتاء: {e}")


async def cmd_explain(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    if over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    msg = update.message
    topic = " ".join(context.args).strip()
    if not topic and msg.reply_to_message and msg.reply_to_message.text:
        topic = msg.reply_to_message.text
    if not topic:
        await msg.reply_text("اكتب: /explain موضوع — مثال: /explain قانون أوم")
        return
    await typing(context, msg.chat_id)
    try:
        answer = await gemini_generate(
            [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": "اشرح الموضوع التالي شرحاً مبسطاً من الصفر لطالب مبتدئ: ابدأ "
                            "بفكرة عامة بسيطة، ثم الخطوات والمفاهيم الأساسية بنقاط قصيرة، ثم "
                            "مثال عملي، ثم خطأ شائع يجب تجنبه، وأخيراً خلاصة بثلاث نقاط. "
                            "اكتب بلغة المستخدم، بعناوين قصيرة تبدأ بـ #، بدون أي ** أو *:\n\n"
                            + topic[:MAX_TEXT_CHARS]
                        }
                    ],
                }
            ],
            max_tokens=2048,
            chat_id=msg.chat_id,
        )
    except Exception as e:
        record_error("explain", str(e))
        await msg.reply_text(f"ما كدرت أشرح: {e}")
        return
    add_history(msg.chat_id, "user", "/explain " + topic[:200])
    add_history(msg.chat_id, "model", answer[:2000])
    add_topic("explain", topic)
    await msg.reply_text(answer[:3900])


SAY_REQUEST_RE = re.compile(
    r"^\s*(?:سمعني|سمعنيلي|سمّعني|سمعنا|اقرأ\s*لي|اقرألي|اقرالي|اقرأ|أقرأ|قلي|قليلي|كلي|قول\s*لي|قولي|شغللي|شغل\s*لي|"
    r"تكدر\s*تقلي|read\s+me|say\s+out|recite)\s*",
    re.I,
)


async def cmd_say(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    text = " ".join(context.args).strip()
    if not text and msg.reply_to_message and msg.reply_to_message.text:
        text = msg.reply_to_message.text.strip()
    if not text:
        await msg.reply_text(
            "اكتب: /say النص اللي تريد أسمعه بصوت — أو /say سمعني سورة الفاتحة — أو رُد على رسالة بـ /say"
        )
        return
    await typing(context, msg.chat_id)
    speak = text
    m = SAY_REQUEST_RE.match(text)
    if m and text[m.end():].strip():
        req = text[m.end():].strip()
        try:
            speak = await gemini_generate(
                [
                    {
                        "role": "user",
                        "parts": [
                            {
                                "text": "اكتب النص المطلوب التالي جاهزاً للقراءة بصوت عالٍ، بالضبط "
                                "وبدون أي شرح أو مقدمة أو تعليق أو أرقام آيات إن كان قرآناً، "
                                "واكتبه بالعربية كما هو: "
                                + req
                            }
                        ],
                    }
                ],
                max_tokens=1200,
                chat_id=msg.chat_id,
            )
        except Exception as e:
            record_error("say-text", str(e))
            speak = req
        speak = (speak or "").strip() or req
    lang = "ar" if re.search(r"[\u0600-\u06FF]", speak) else "en"
    try:
        audio = await tts_mp3(speak, lang)
        try:
            await msg.reply_voice(voice=audio, caption=speak[:200])
        except Exception:
            await msg.reply_audio(audio=audio, title="AI ADM", caption=speak[:200])
    except Exception as e:
        record_error("say", str(e))
        await msg.reply_text(f"ما كدرت أسوي رسالة صوتية: {e}")


async def cmd_translate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    args = list(context.args or [])
    target = ""
    if args and args[0].lower() in {"ar", "en", "fr", "tr", "de", "es", "ru"}:
        target = args.pop(0).lower()
    text = " ".join(args).strip()
    if not text and msg.reply_to_message and msg.reply_to_message.text:
        text = msg.reply_to_message.text.strip()
    if not text:
        await msg.reply_text("اكتب: /translate النص — أو /translate en النص — أو رُد على رسالة")
        return
    if not target:
        target = "en" if re.search(r"[\u0600-\u06FF]", text) else "ar"
    names = {
        "ar": "العربية", "en": "الإنجليزية", "fr": "الفرنسية", "tr": "التركية",
        "de": "الألمانية", "es": "الإسبانية", "ru": "الروسية",
    }
    await typing(context, msg.chat_id)
    try:
        out = await gemini_generate(
            [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": f"ترجم النص التالي إلى {names.get(target, target)} بدقة، "
                            "وأخرج الترجمة فقط بدون شرح ولا تكرار للنص الأصلي:\n\n"
                            + text[:MAX_TEXT_CHARS]
                        }
                    ],
                }
            ],
            max_tokens=2048,
            chat_id=msg.chat_id,
        )
    except Exception as e:
        record_error("translate", str(e))
        await msg.reply_text(f"ما كدرت أترجم: {e}")
        return
    await msg.reply_text(out[:3900])


async def cmd_quiz(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    if over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    msg = update.message
    topic = " ".join(context.args).strip()
    if not topic and msg.reply_to_message and msg.reply_to_message.text:
        topic = msg.reply_to_message.text
    if not topic:
        await msg.reply_text("اكتب الموضوع بعد الأمر، مثل: /quiz الخلية وأنواعها")
        return
    await typing(context, msg.chat_id)
    try:
        raw = await gemini_generate(
            [{"role": "user", "parts": [{"text": QUIZ_PROMPT + topic[:MAX_TEXT_CHARS]}]}],
            max_tokens=2048,
            chat_id=msg.chat_id,
        )
    except Exception as e:
        record_error("quiz", str(e))
        await msg.reply_text(f"ما كدرت أعمل الأسئلة: {e}")
        return
    qs = parse_quiz(raw)
    add_history(msg.chat_id, "user", "/quiz " + topic[:200])
    add_history(msg.chat_id, "model", raw[:2000])
    add_topic("quiz", topic)
    if len(qs) < 2:
        await msg.reply_text(raw[:3900])
        return
    QUIZ_STATE[msg.chat_id] = {"qs": qs, "i": 0, "score": 0, "topic": topic[:80]}
    bump_usage(update.effective_user.id, "quiz")
    await msg.reply_text(f"🎯 اختبار {len(qs)} أسئلة — اختر الجواب من الأزرار")
    await send_quiz_question(context, msg.chat_id, QUIZ_STATE[msg.chat_id])


TEACH_PROMPT = (
    "أنت مدرّس خاص. الموضوع: {topic}. اطرح سؤالاً واحداً متوسط الصعوبة لتقييم مستوى الطالب، "
    "بلا شرح وبلا إجابة. السؤال قصير وواضح، بلغة المستخدم."
)
TEACH_EVAL_PROMPT = (
    "أنت مدرّس خاص يقيّم جواب الطالب عن سؤاله في موضوع: {topic}.\n"
    "السؤال: {q}\nجواب الطالب: {a}\n"
    'أعد JSON فقط: {"verdict":"correct|partial|wrong","score":0-10,'
    '"feedback":"جملة قصيرة تُصحّح الفهم","next":"سؤال تالٍ أصعب قليلاً، أو نص فارغ إذا الطالب جاهز"}'
)


async def _teach_question(topic: str, chat_id: int) -> str:
    return await gemini_generate(
        [{"role": "user", "parts": [{"text": TEACH_PROMPT.replace("{topic}", topic)[:1500]}]}],
        max_tokens=400,
        chat_id=chat_id,
    )


async def cmd_teach(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    if over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    msg = update.message
    topic = " ".join(context.args).strip()
    if not topic:
        await msg.reply_text(
            "اكتب: /teach الموضوع — مثال: /teach الفيزياء\n"
            "أنا أسألك وأنت تجاوب، وأصحّحلك وأنتقل لأصعب. /stopteach لإيقاف الجلسة."
        )
        return
    await typing(context, msg.chat_id)
    try:
        q = await _teach_question(topic, msg.chat_id)
    except Exception as e:
        record_error("teach", str(e))
        await msg.reply_text(f"ما كدرت أبدأ الجلسة: {e}")
        return
    TEACH_STATE[msg.chat_id] = {"topic": topic[:80], "q": q, "scores": []}
    add_topic("teach", topic)
    await msg.reply_text(f"🎓 جلسة تعليمية: {topic[:80]}\n\n{q}\n\n(/stopteach للإيقاف)")


async def cmd_stopteach(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    chat_id = update.message.chat_id
    st = TEACH_STATE.pop(chat_id, None)
    if not st:
        await update.message.reply_text("ماكو جلسة تعليمية شغالة.")
        return
    sc = st.get("scores") or []
    avg = round(sum(sc) / len(sc), 1) if sc else 0
    await update.message.reply_text(f"🛑 وقفت الجلسة. متوسط درجاتك: {avg}/10")


async def handle_teach_answer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    msg = update.message
    chat_id = msg.chat_id
    st = TEACH_STATE.get(chat_id)
    if not st:
        return False
    ans = (msg.text or "").strip()
    if not ans:
        return False
    await typing(context, chat_id)
    try:
        raw = await gemini_generate(
            [{"role": "user", "parts": [{"text": (
                TEACH_EVAL_PROMPT.replace("{topic}", st["topic"])
                .replace("{q}", st["q"][:800])
                .replace("{a}", ans[:800])
            )[:2500]}]}],
            max_tokens=600,
            chat_id=chat_id,
        )
    except Exception as e:
        record_error("teach-eval", str(e))
        await msg.reply_text(f"ما كدرت أصحّح: {e}")
        return True
    data = _extract_json(raw) or {}
    verdict = str(data.get("verdict") or "").lower()
    emoji = {"correct": "✅", "partial": "🟡", "wrong": "❌"}.get(verdict, "🟡")
    try:
        score = max(0, min(10, int(float(data.get("score", 5)))))
    except Exception:
        score = 5
    feedback = str(data.get("feedback") or "").strip()[:1200]
    nxt = str(data.get("next") or "").strip()
    st["scores"].append(score)
    bump_usage(update.effective_user.id, "teach")
    out = f"{emoji} {score}/10"
    if feedback:
        out += f"\n{feedback}"
    if nxt:
        st["q"] = nxt
        out += f"\n\n➡️ {nxt[:1500]}"
    else:
        TEACH_STATE.pop(chat_id, None)
        sc = st.get("scores") or [score]
        avg = round(sum(sc) / len(sc), 1)
        out += f"\n\n🏁 خلصت الجلسة — متوسطك {avg}/10 على {len(sc)} أسئلة"
    await reply_long(msg, out)
    return True


async def cmd_review(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    uid = update.effective_user.id
    # /review N — عدد الأسئلة (افتراضي 5، حد أقصى 30)
    REVIEW_MAX = 30
    limit = 5
    args = context.args or []
    if args and args[0].lstrip("+-").isdigit():
        try:
            n = int(args[0])
            if 1 <= n <= REVIEW_MAX:
                limit = n
        except ValueError:
            pass
    qs = due_wrong(uid, limit)
    used_anytime = False
    line = f"🔁 نراجع أخطاءك — {len(qs)} أسئلة صار وقتها"
    if not qs:
        qs = due_wrong(uid, limit, any_time=True)
        line = f"🔁 ماكو شي مستحق اليوم، بس هذي أخطاؤك المحفوظة — {len(qs)} أسئلة كنت غلط بيها"
        used_anytime = True
    if not qs:
        await msg.reply_text(
            "ما عندك أخطاء محفوظة. أي اختبار تخلصه بأخطاء تنحفظ تلقائياً، وبعدين /review يراجعك بيها."
        )
        return
    # أسئلة any_time مو مستحقة فعلاً — لا نأجلها في reschedule_wrong
    if used_anytime:
        rids = []
    else:
        rids = sorted({q.get("_rid") for q in qs if q.get("_rid")})
    QUIZ_STATE[msg.chat_id] = {
        "qs": qs,
        "i": 0,
        "score": 0,
        "topic": "مراجعة الأخطاء",
        "review": True,
        "rids": rids,
    }
    await msg.reply_text(line)
    await send_quiz_question(context, msg.chat_id, QUIZ_STATE[msg.chat_id])


async def cmd_clearreview(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    uid = update.effective_user.id
    conn = _db()
    try:
        _wrong_db(conn)
        cur = conn.execute("DELETE FROM wrongq WHERE user_id = ?", (uid,))
        conn.commit()
        n = cur.rowcount or 0
    finally:
        conn.close()
    if n:
        await update.message.reply_text(f"🗂️ أرشفت أخطاءك المحفوظة ({n} صفوف). أي اختبار جديد يغلط بيه يرجع ينحفظ.")
    else:
        await update.message.reply_text("ماكو شي محفوظ حتى أرشفه.")


async def cmd_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    text = " ".join(context.args).strip()
    if not text and msg.reply_to_message and (msg.reply_to_message.text or "").strip():
        text = msg.reply_to_message.text.strip()
    if not text:
        await msg.reply_text("اكتب: /save الملخص اللي تريد تحفظه — أو رُد على رسالة بـ /save")
        return
    nid = save_note(update.effective_user.id, text)
    await msg.reply_text(f"حفظتها ✅ رقم الملخص #{nid} — شوفها بأمر /notes")


async def cmd_notes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    rows = list_notes(update.effective_user.id)
    if not rows:
        await update.message.reply_text("ما عندك ملخصات محفوظة بعد. استخدم /save حتى تضيف واحد.")
        return
    lines = ["📝 ملخصاتك المحفوظة:"]
    for nid, text, ts in rows:
        snippet = text.replace("\n", " ")[:60]
        lines.append(f"#{nid} — {snippet}")
    lines.append("لعرض واحد: /shownote رقمه — للحذف: /delnote رقمه")
    await update.message.reply_text("\n".join(lines)[:3900])


async def cmd_shownote(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    arg = " ".join(context.args).strip().lstrip("#")
    if not arg.isdigit():
        await update.message.reply_text("اكتب: /shownote رقم الملخص")
        return
    row = get_note(update.effective_user.id, int(arg))
    if not row:
        await update.message.reply_text("ما لكيت هذا الملخص.")
        return
    await update.message.reply_text(row[1][:3900])


async def cmd_delnote(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    arg = " ".join(context.args).strip().lstrip("#")
    if not arg.isdigit():
        await update.message.reply_text("اكتب: /delnote رقم الملخص")
        return
    ok = delete_note(update.effective_user.id, int(arg))
    await update.message.reply_text("انحذف ✅" if ok else "ما لكيت هذا الملخص.")


async def cmd_remind(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    args = context.args or []
    if len(args) < 2:
        await update.message.reply_text("اكتب: /remind 30m نص — أو /remind 18:30 نص")
        return
    due = parse_when(args[0])
    if due is None:
        await update.message.reply_text("ما فهمت الوقت. جرب مثل: 30m أو 2h أو 18:30")
        return
    text = " ".join(args[1:]).strip()
    add_reminder(update.effective_chat.id, text, due)
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(due))
    await update.message.reply_text(f"تم ✅ راح أذكّرك: {when}")


async def cmd_reminders(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    rows = list_reminders(update.effective_chat.id)
    if not rows:
        await update.message.reply_text("ما عندك تذكيرات.")
        return
    lines = ["⏰ تذكيراتك:"]
    for rid, text, due in rows:
        lines.append(f"#{rid} — {time.strftime('%m-%d %H:%M', time.localtime(due))} — {text[:60]}")
    await update.message.reply_text("\n".join(lines)[:3900])


async def on_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    if over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    msg = update.message
    voice = msg.voice or msg.audio
    if voice is None:
        return
    if voice.file_size and voice.file_size > MAX_FILE_MB * 1024 * 1024:
        await msg.reply_text("التسجيل أكبر من 20 ميغا وهذا حد تلغرام نفسه للبوتات. قصّ المقطع أو اضغطه أو دزه رابط وأنا أسمعه.")
        return
    await typing(context, msg.chat_id)
    try:
        tg_file = await context.bot.get_file(voice.file_id)
        data = bytes(await tg_file.download_as_bytearray())
        b64 = base64.b64encode(data).decode("ascii")
        mime = getattr(voice, "mime_type", None) or "audio/ogg"
        parts = [
            {"inlineData": {"mimeType": mime, "data": b64}},
            {"text": "فرّغ الرسالة الصوتية التالية ثم نفّذ ما فيها أو جاوب سؤالها بلغة المستخدم."},
        ]
        await chat_reply_stream(msg, msg.chat_id, parts, "[رسالة صوتية]")
    except Exception as e:
        record_error("voice", str(e))
        await msg.reply_text(f"ما كدرت أفهم التسجيل: {e}")


async def cmd_plan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    if over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    details = " ".join(context.args).strip()
    if not details:
        await update.message.reply_text(
            "اكتب: /plan المواد وتواريخ الامتحانات — مثال: /plan رياضيات الخميس، كيمياء 20/1"
        )
        return
    await typing(context, update.effective_chat.id)
    try:
        answer = await gemini_generate(
            get_history(update.effective_chat.id)
            + [{"role": "user", "parts": [{"text":
                "اعمل خطة مراجعة عملية ومنظمة للطالب حسب المواد والتواريخ التالية. "
                "قسّمها على الأيام، وحدد لكل يوم ماذا يدرس وكم ساعة، وأضف نصائح قصيرة للمراجعة. "
                "اكتبها بلغة المستخدم، بشكل واضح ومرتب:\n\n" + details[:MAX_TEXT_CHARS]}]}],
            max_tokens=2048,
            chat_id=update.effective_chat.id,
        )
    except Exception as e:
        record_error("plan", str(e))
        await update.message.reply_text(f"ما كدرت أعمل الخطة: {e}")
        return
    add_history(update.effective_chat.id, "user", "/plan " + details[:200])
    add_history(update.effective_chat.id, "model", answer[:2000])
    add_topic("plan", details)
    await update.message.reply_text(answer[:3900])


FLASH_PROMPT = (
    "اعمل 8 بطاقات مراجعة قصيرة وواضحة عن الموضوع التالي بلغة المستخدم. "
    'أعد JSON فقط بهذا الشكل بلا أي شرح: {"cards":[{"q":"سؤال","a":"جواب قصير"}]}. '
    "الأسئلة من نفس مستوى المحتوى، والجواب لا يزيد عن سطرين.\n\nالموضوع:\n"
)


async def _send_flashcard(context, chat_id: int) -> None:
    st = FLASH_STATE.get(chat_id)
    if not st:
        return
    i = st["i"]
    cards = st["cards"]
    if i >= len(cards):
        FLASH_STATE.pop(chat_id, None)
        done = st.get("known", 0)
        total = len(cards)
        extra = ""
        if st.get("unk"):
            extra = "\n\n📌 تحتاج مراجعة:\n" + "\n".join(
                f"• {q[:100]}" for q in st["unk"][:8]
            )
        await context.bot.send_message(
            chat_id=chat_id,
            text=f"🏁 خلصت البطاقات ({done}/{total} عرفتها).{extra}",
        )
        return
    c = cards[i]
    kb = InlineKeyboardMarkup(
        [[
            InlineKeyboardButton("🔁 اقلب", callback_data=f"fc:flip:{i}"),
            InlineKeyboardButton("✅ أعرفها", callback_data=f"fc:ok:{i}"),
            InlineKeyboardButton("❌ ما أعرفها", callback_data=f"fc:no:{i}"),
        ]]
    )
    await context.bot.send_message(
        chat_id=chat_id,
        text=f"🃏 ({i + 1}/{len(cards)}) {str(c.get('q', ''))[:3500]}",
        reply_markup=kb,
    )


async def cmd_flashcards(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    if over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    msg = update.message
    topic = " ".join(context.args).strip()
    if not topic:
        await update.message.reply_text("اكتب: /flashcards الموضوع — مثال: /flashcards الخلية")
        return
    await typing(context, msg.chat_id)
    try:
        raw = await gemini_generate(
            [{"role": "user", "parts": [{"text": FLASH_PROMPT + topic[:1500]}]}],
            max_tokens=2048,
            chat_id=msg.chat_id,
        )
    except Exception as e:
        record_error("flashcards", str(e))
        await msg.reply_text(f"ما كدرت أعمل البطاقات: {e}")
        return
    data = _extract_json(raw)
    cards = []
    if data and isinstance(data.get("cards"), list):
        for c in data["cards"]:
            if isinstance(c, dict) and str(c.get("q", "")).strip():
                cards.append({"q": str(c.get("q", "")).strip(), "a": str(c.get("a", "")).strip()})
    if not cards:
        await msg.reply_text("ما كدرت أطلع البطاقات، جرب مرة ثانية.")
        return
    add_history(msg.chat_id, "user", "/flashcards " + topic[:200])
    add_history(msg.chat_id, "model", "[بطاقات تفاعلية]")
    add_topic("flashcards", topic)
    bump_usage(update.effective_user.id, "flashcards")
    FLASH_STATE[msg.chat_id] = {"cards": cards[:10], "i": 0, "known": 0, "unk": [], "topic": topic[:80]}
    await _send_flashcard(context, msg.chat_id)


async def fc_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if q is None:
        return
    data = q.data or ""
    if not allowed(update):
        await q.answer()
        return
    chat_id = q.message.chat_id
    st = FLASH_STATE.get(chat_id)
    if not st:
        await q.answer("خلصت الجلسة. ابدأ /flashcards من جديد.", show_alert=True)
        return
    try:
        _t, act, i_s = data.split(":")
        i = int(i_s)
    except Exception:
        await q.answer()
        return
    if i != st["i"]:
        await q.answer()
        return
    c = st["cards"][i]
    if act == "flip":
        await q.answer()
        await q.message.reply_text(f"💡 {str(c.get('a', ''))[:3500]}")
        return
    if act == "ok":
        st["known"] += 1
        await q.answer("✅")
    elif act == "no":
        st.setdefault("unk", []).append(str(c.get("q", "")))
        await q.answer("📌 حفظتها للمراجعة")
    else:
        await q.answer()
        return
    try:
        await q.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    st["i"] += 1
    await _send_flashcard(context, chat_id)


async def cmd_exam(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    if over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    msg = update.message
    topic = " ".join(context.args).strip()
    if not topic:
        await msg.reply_text("اكتب: /exam الموضوع — مثال: /exam الفيزياء")
        return
    await typing(context, msg.chat_id)
    try:
        notes = await gemini_generate(
            get_history(msg.chat_id)
            + [{"role": "user", "parts": [{"text":
                "اعمل امتحان اختيار من متعدد (MCQ) جاهز للطباعة عن الموضوع التالي، بلغة المستخدم، "
                "واتبع هذا الشكل بالضبط:\n"
                "# امتحان: (اسم الموضوع)\n"
                "## أسئلة اختيار من متعدد\n"
                "1. نص السؤال الأول\n"
                "أ) الخيار الأول\n"
                "ب) الخيار الثاني\n"
                "ج) الخيار الثالث\n"
                "د) الخيار الرابع\n"
                "2. نص السؤال الثاني\n"
                "أ) ...\n"
                "وهكذا حتى 25 سؤالاً على الأقل (أو 15 إذا كان الموضوع قصيراً).\n"
                "## أسئلة مقالية قصيرة\n"
                "1. سؤال قصير\n"
                "2. سؤال قصير\n"
                "وبعد كل الأسئلة:\n"
                "# نموذج الأجوبة\n"
                "1. ب\n"
                "2. أ\n"
                "وهكذا لكل الأسئلة، مع سطر قصير للسؤال المقالي.\n"
                "قواعد مهمة: كل خيار في سطر مستقل، لا تكتب أي رموز ماركداون مثل ** أو *، "
                "لا تكتب أي حديث عن الملفات أو تعليمات نسخ ولصق، ولا تكرر السؤال في الأجوبة، "
                "ولا تسأل عن مؤلف أي ملف أو اسم الدكتور. "
                "الموضوع:\n\n" + topic[:MAX_TEXT_CHARS]}]}],
            max_tokens=8000,
            chat_id=msg.chat_id,
        )
    except Exception as e:
        record_error("exam", str(e))
        await msg.reply_text(f"ما كدرت أعمل الامتحان: {e}")
        return
    notes = clean_answer_key(notes)
    add_history(msg.chat_id, "user", "/exam " + topic[:200])
    add_history(msg.chat_id, "model", notes[:2000])
    add_topic("exam", topic)
    path = await asyncio.to_thread(build_docx, notes)
    try:
        with open(path, "rb") as fh:
            await msg.reply_document(
                document=fh, filename="AI_ADM_Exam.docx", caption="امتحانك التجريبي جاهز 📝"
            )
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


async def cmd_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        await update.message.reply_text("هذا الأمر للمالك فقط.")
        return
    msg = update.message
    text = " ".join(context.args).strip()
    if not text and msg.reply_to_message and msg.reply_to_message.text:
        text = msg.reply_to_message.text
    if not text:
        await msg.reply_text("اكتب: /broadcast النص — أو رُد على رسالة بـ /broadcast")
        return
    conn = _db()
    try:
        rows = conn.execute("SELECT user_id FROM users").fetchall()
    finally:
        conn.close()
    sent = 0
    failed = 0
    for (uid,) in rows:
        if is_banned(uid):
            failed += 1
            continue
        if ALLOWED_USER_IDS and uid not in ALLOWED_USER_IDS:
            failed += 1
            continue
        try:
            await context.bot.send_message(chat_id=uid, text=text[:3900])
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)
    report = f"انرسلت لـ {sent} مستخدم"
    if failed:
        report += f" وفشلت لـ {failed}"
    await msg.reply_text(report)


async def cmd_new(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    clear_history(update.effective_chat.id)
    await update.message.reply_text("تمام، بدينا محادثة جديدة ✅")


async def cmd_sum(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    if over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    msg = update.message
    chat_id = msg.chat_id
    text = " ".join(context.args).strip()
    if not text and msg.reply_to_message and msg.reply_to_message.text:
        text = msg.reply_to_message.text
    if not text:
        await msg.reply_text("أرسل /sum مع النص، أو رُد به على رسالة، أو أرسل ملف.")
        return
    await typing(context, chat_id)
    if len(text) > CHUNK_CHARS:
        await msg.reply_text("النص طويل — أقسّمه وألخّص كل جزء...")
        try:
            text = await condense_text(chat_id, text)
        except GeminiError as e:
            record_error("sum-chunk", str(e))
            await msg.reply_text(str(e))
            return
    clipped = text
    try:
        answer = await gemini_generate(
            get_history(chat_id)
            + [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": "لخّص ما يلي بلغة المستخدم، بنقاط قصيرة وواضحة، "
                            "مع الأفكار الرئيسية (إذا كان المطلوب موضوعاً فاكتب تلخيصاً عنه):\n\n"
                            + clipped
                        }
                    ],
                }
            ],
            max_tokens=2048,
            chat_id=chat_id,
        )
    except Exception as e:
        record_error("sum", str(e))
        await msg.reply_text(f"ما كدرت ألخص: {e}")
        return
    add_topic("sum", text[:100])
    await reply_long(msg, answer)


async def cmd_file(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    if over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    msg = update.message
    topic = " ".join(context.args).strip()
    if not topic and msg.reply_to_message and msg.reply_to_message.text:
        topic = msg.reply_to_message.text
    if not topic:
        await msg.reply_text(
            "اكتب الموضوع بعد الأمر، مثل: /file ملخص عن الخلية وأنواعها\n"
            "أو رُد به على نص/رسالة ويصنعلك ملف Word منها."
        )
        return
    await typing(context, msg.chat_id)
    try:
        notes = await gemini_generate(
            get_history(msg.chat_id)
            + [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": "اكتب ملاحظات دراسة منظّمة وجاهزة للحفظ عن الموضوع التالي، "
                            "بلغة المستخدم (عربي إن كان عربياً). استخدم عناوين قصيرة تبدأ بـ # "
                            "ونقاط تبدأ بـ - بدون أي تنسيق ماركداون (بدون **)، وبدون أي حديث "
                            "عن الملفات أو تعليمات نسخ ولصق. الموضوع:\n\n" + topic[:MAX_TEXT_CHARS]
                        }
                    ],
                }
            ],
            max_tokens=4096,
            chat_id=msg.chat_id,
        )
    except Exception as e:
        record_error("file", str(e))
        await msg.reply_text(f"ما كدرت أجيب المحتوى: {e}")
        return
    add_history(msg.chat_id, "user", "/file " + topic[:200])
    add_history(msg.chat_id, "model", notes[:2000])
    add_topic("file", topic)
    path = await asyncio.to_thread(build_docx, notes)
    try:
        with open(path, "rb") as fh:
            await msg.reply_document(
                document=fh, filename="AI_ADM_Notes.docx", caption="ملاحظاتك جاهزة 📄"
            )
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


async def cmd_pdf(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    if over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    msg = update.message
    topic = " ".join(context.args).strip()
    if not topic and msg.reply_to_message and msg.reply_to_message.text:
        topic = msg.reply_to_message.text
    if not topic:
        await msg.reply_text("اكتب: /pdf الموضوع — مثال: /pdf ملخص الخلية")
        return
    await typing(context, msg.chat_id)
    try:
        notes = await gemini_generate(
            get_history(msg.chat_id)
            + [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": "اكتب ملاحظات دراسة منظّمة وجاهزة للحفظ عن الموضوع التالي، "
                            "بلغة المستخدم. استخدم عناوين قصيرة تبدأ بـ # ونقاط تبدأ بـ - بدون "
                            "أي تنسيق ماركداون (بدون **)، وبدون أي حديث عن PDF أو الملفات أو "
                            "تعليمات نسخ ولصق. الموضوع:\n\n"
                            + topic[:MAX_TEXT_CHARS]
                        }
                    ],
                }
            ],
            max_tokens=4096,
            chat_id=msg.chat_id,
        )
    except Exception as e:
        record_error("pdf", str(e))
        await msg.reply_text(f"ما كدرت أجيب المحتوى: {e}")
        return
    add_history(msg.chat_id, "user", "/pdf " + topic[:200])
    add_history(msg.chat_id, "model", notes[:2000])
    add_topic("pdf", topic)
    _t = (topic or "").strip()
    _title_arg = ""
    if (
        _t
        and len(_t) <= 50
        and not re.search(r"(سويلي|سولي|سوي|اعملي|اعمل|اريد|أريد|ملخص|لخص|جدول|صور|pdf|عن|في)", _t, re.I)
    ):
        _title_arg = _t[:60]
    path = await build_pdf_pro(notes, title=_title_arg)
    try:
        with open(path, "rb") as fh:
            await msg.reply_document(
                document=fh, filename="AI_ADM_Notes.pdf", caption="ملاحظاتك PDF جاهزة 📄"
            )
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


async def cmd_img(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    if over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    msg = update.message
    prompt = " ".join(context.args).strip()
    if msg.reply_to_message and msg.reply_to_message.photo:
        await improve_photo(update, context, msg.reply_to_message.photo[-1].file_id, prompt)
        return
    prompt = clean_image_prompt(prompt)
    if not prompt:
        await msg.reply_text("اكتب وصف الصورة بعد الأمر، مثل: /img خلية نبات")
        return
    await typing(context, msg.chat_id)
    if text_image.looks_like_text_card(prompt):
        if await text_image.text_card_from_request(msg, prompt):
            add_history(msg.chat_id, "user", prompt[:2000])
            add_history(msg.chat_id, "model", "[صورة نص مرسوم]")
            return
    if _AR_RE.search(prompt) and await _arabic_overlay_image(msg, prompt):
        add_history(msg.chat_id, "user", prompt[:2000])
        add_history(msg.chat_id, "model", "[صورة مع كتابة عربية]")
        return
    if await image_studio.send_image(msg, update.effective_user.id, prompt):
        add_history(msg.chat_id, "user", prompt[:2000])
        add_history(msg.chat_id, "model", "[صورة مولّدة]")


async def improve_photo(
    update: Update, context: ContextTypes.DEFAULT_TYPE, file_id: str, extra: str = ""
) -> None:
    msg = update.message
    await typing(context, msg.chat_id)
    try:
        desc = await describe_image_for_prompt(context, file_id, msg.chat_id, extra)
    except Exception as e:
        record_error("img-describe", str(e))
        await msg.reply_text(f"ما كدرت أقرا الصورة: {e}")
        return
    if not desc:
        await msg.reply_text("ما كدرت أفهم الصورة — جرب ترسلها مرة ثانية.")
        return
    prompt = desc + ", highly detailed, high quality, clean composition, sharp focus"
    try:
        data = await make_image(prompt)
        await msg.reply_photo(photo=data, caption="🎨 نسخة محسّنة ✨")
    except Exception as e:
        record_error("img-improve", str(e))
        await msg.reply_text(f"ما كدرت أولّد الصورة: {e}")


MAX_LINK_BYTES = 18 * 1024 * 1024


async def public_ips(url: str) -> list[str]:
    """Resolve once; return the addresses only if every one of them is public."""
    try:
        u = urllib.parse.urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            return []
        infos = await asyncio.get_running_loop().getaddrinfo(
            u.hostname, u.port or 443, type=socket.SOCK_STREAM
        )
        ips: list[str] = []
        for info in infos:
            raw = info[4][0]
            ip = ipaddress.ip_address(raw.split("%")[0])
            ip = getattr(ip, "ipv4_mapped", None) or ip
            if not ip.is_global or ip.is_multicast:
                return []
            if raw not in ips:
                ips.append(raw)
        return ips
    except (OSError, ValueError):
        return []


async def fetch_link(url: str):
    """Download a link, connecting only to the address that was checked."""
    for _hop in range(6):
        ips = await public_ips(url)
        if not ips:
            raise GeminiError("هذا الرابط مو مسموح أو ما ينفتح.")
        target = httpx.URL(url)
        headers = {"User-Agent": "Mozilla/5.0 (AI ADM bot)", "Host": target.netloc.decode("ascii")}
        # TLS still verifies the certificate against the real host name
        extensions = {"sni_hostname": target.raw_host.decode("ascii")}
        for n, ip in enumerate(ips):
            try:
                # trust_env=False: a proxy would resolve the name again
                async with httpx.AsyncClient(timeout=120, follow_redirects=False, trust_env=False) as client:
                    async with client.stream(
                        "GET", target.copy_with(host=ip), headers=headers, extensions=extensions
                    ) as r:
                        if r.is_redirect and r.headers.get("location"):
                            url = urllib.parse.urljoin(url, r.headers["location"])
                            break
                        data = bytearray()
                        async for piece in r.aiter_bytes():
                            data += piece
                            if len(data) > MAX_LINK_BYTES:
                                raise GeminiError("الملف بالرابط أكبر من 18 ميغا.")
                        return r.status_code, r.headers, bytes(data)
            except httpx.ConnectError:
                if n == len(ips) - 1:
                    raise
    raise GeminiError("الرابط بيه تحويلات هواية.")


async def on_link(update: Update, context: ContextTypes.DEFAULT_TYPE, url: str) -> None:
    msg = update.message
    chat_id = msg.chat_id
    await msg.reply_text("⏳ أنزّل الرابط وأقراه...")
    try:
        status, headers, data = await fetch_link(url)
    except Exception as e:
        await msg.reply_text(f"ما كدرت أنزّل الرابط: {e}")
        return
    if status != 200:
        await msg.reply_text(f"الرابط ردّ ({status}) — تأكد إنه صحيح ومفتوح.")
        return
    ctype = (headers.get("content-type") or "").lower()
    name = urllib.parse.unquote(url.split("?")[0].rstrip("/").split("/")[-1]) or "link"
    if "pdf" in ctype or data[:4] == b"%PDF":
        fname = name if name.lower().endswith(".pdf") else name + ".pdf"
    elif "html" in ctype or data.lstrip()[:1].startswith(b"<"):
        fname = name + ".html"
        html = data.decode("utf-8", errors="ignore")
        html = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
        txt = re.sub(r"(?is)<[^>]+>", " ", html)
        txt = re.sub(r"\s+", " ", txt)
        data = txt.encode("utf-8")
    else:
        fname = name
    try:
        text = await asyncio.to_thread(extract_text, fname, data)
    except Exception as e:
        await msg.reply_text(f"ما كدرت أقرا الرابط: {e}")
        return
    if not text.strip():
        await msg.reply_text("الرابط ما بيه نص أقراه.")
        return
    if len(text) > MAX_DOC_CHARS:
        await msg.reply_text(
            f"⚠️ الملف طويل جداً: راح أقرا أول {MAX_DOC_CHARS * 100 // len(text)}% منه فقط. قسّمه حتى ما يضيع شي."
        )
    clipped = text[:MAX_DOC_CHARS]
    DOC_CACHE[chat_id] = clipped
    COND_CACHE.pop(chat_id, None)
    if len(DOC_CACHE) > 50:
        DOC_CACHE.pop(next(iter(DOC_CACHE)))
    try:
        RICH_CACHE.pop(chat_id, None)
        RICH_CACHE[chat_id] = await asyncio.to_thread(extract_doc_blocks, fname, data)
        if len(RICH_CACHE) > 20:
            RICH_CACHE.pop(next(iter(RICH_CACHE)))
    except Exception:
        log.warning("rich cache failed (link)", exc_info=True)
    try:
        save_doc_state(chat_id, clipped, RICH_CACHE.get(chat_id, []), DOC_LANG.get(chat_id, "ar"))
    except Exception:
        log.warning("save doc state failed (link)", exc_info=True)
    await msg.reply_text(
        f"وصلني الرابط ✅ ({fname[:40]}) — اللغة الحالية: "
        f"{LANG_NAMES.get(DOC_LANG.get(chat_id, 'ar'), 'العربية')}\n"
        "شنو تريد أسوي بيه؟ اختار من الأزرار:",
        reply_markup=doc_menu_kb(),
    )


async def build_reply_context(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    """Describe the message the user replied to: text, caption, image or file."""
    msg = update.message
    ref = msg.reply_to_message
    if ref is None:
        return ""
    who = (
        "البوت"
        if (ref.from_user is not None and ref.from_user.id == context.bot.id)
        else "المستخدم"
    )
    parts: list[str] = []
    text = (ref.text or "").strip()
    cap = (ref.caption or "").strip()
    if text:
        parts.append(f"رسالة سابقة من {who}: " + text[:1500])
    if cap:
        parts.append(f"تعليق على صورة أو ملف من {who}: " + cap[:500])
    photo = getattr(ref, "photo", None)
    doc = getattr(ref, "document", None)
    img_doc = doc if (doc is not None and (doc.mime_type or "").startswith("image/")) else None
    if (photo or img_doc) and not text:
        file_id = photo[-1].file_id if photo else img_doc.file_id
        mime = "image/jpeg" if photo else (img_doc.mime_type or "image/jpeg")
        try:
            tg_file = await context.bot.get_file(file_id)
            data = bytes(await tg_file.download_as_bytearray())
            if len(data) <= 8 * 1024 * 1024:
                desc = await gemini_generate(
                    [
                        {
                            "role": "user",
                            "parts": [
                                {
                                    "inlineData": {
                                        "mimeType": mime,
                                        "data": base64.b64encode(data).decode(),
                                    }
                                },
                                {"text": "صف هذه الصورة بجملتين بالعربي، بدقة واختصار."},
                            ],
                        }
                    ],
                    max_tokens=300,
                    chat_id=msg.chat_id,
                )
                parts.append("صورة رد عليها المستخدم — وصفها: " + desc.strip()[:500])
            else:
                parts.append("صورة سابقة (كبيرة، ما كدرت أقراها هالمرة)")
        except Exception as e:
            log.warning("reply photo describe failed: %s", type(e).__name__)
            parts.append("صورة سابقة (ما كدرت أقراها هالمرة)")
    elif doc is not None:
        state = None
        try:
            state = load_doc_state(msg.chat_id)
        except Exception:
            state = None
        if state and (state[0] or "").strip():
            fname = (doc.file_name or "ملف")[:80]
            parts.append(
                f"رد المستخدم على ملف اسمه {fname} — مقتطف من آخر ملف تمت معالجته "
                "في المحادثة (قد لا يكون نفسه): " + state[0].strip()[:1200]
            )
        else:
            parts.append(f"ملف سابق اسمه {doc.file_name or 'ملف'} (ما عندي نصه هالمرة)")
    if not parts:
        return ""
    return "سياق الرد (المستخدم عامل رد على هذه الرسالة):\n" + "\n".join(parts) + "\n\n"


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    if over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    msg = update.message
    text = (msg.text or "").strip()
    if not text:
        return
    if re.match(r"^https?://\S+$", text):
        await on_link(update, context, text)
        return
    if msg.chat_id in TEACH_STATE:
        if await handle_teach_answer(update, context):
            return
    pending = PENDING.pop(msg.chat_id, None)
    if pending:
        context.args = text.split()
        handler = {
            "plan": cmd_plan,
            "flashcards": cmd_flashcards,
            "exam": cmd_exam,
            "file": cmd_file,
            "pdf": cmd_pdf,
            "img": cmd_img,
            "quiz": cmd_quiz,
            "drug": cmd_drug,
            "calc": cmd_calc,
            "compare": cmd_compare,
            "think": cmd_think,
        }.get(pending)
        if handler:
            await handler(update, context)
            return
    tclean = text.strip()
    if tclean in SECTION_TEXTS:
        body, _rows = SECTION_TEXTS[tclean]
        kb = section_kb(tclean)
        if kb is not None:
            await msg.reply_text(body, reply_markup=kb)
        else:
            await msg.reply_text(body)
        return
    if text in MENU_HINTS:
        await msg.reply_text(MENU_HINTS[text])
        return
    if text == "❓ المساعدة":
        await msg.reply_text(HELP_TEXT, reply_markup=main_menu_kb())
        return
    low = text.lower()
    if re.search(r"(?<!ت)ذك(?:ّ)?رني|فكرني|نبهني", text) and not is_image_request(text):
        due, rest = parse_natural_when(text)
        if due is not None:
            body = re.sub(r"(?<!ت)ذك(?:ّ)?رني|فكرني|نبهني", " ", rest)
            body = re.sub(r"\s+", " ", body).strip(" .،,:-")
            if not body:
                body = "تذكير"
            add_reminder(msg.chat_id, body, due)
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(due))
            await msg.reply_text(f"تم ✅ راح أذكّرك: {when} — {body[:120]}")
            return
    if re.fullmatch(
        r"[\s/]*(?:review|مراجعة|مراجعتي|راجعني|راجعني أسئلتي|راجع أخطائي|راجع أسئلتي)[\s!؟?.,]*",
        low,
    ):
        await cmd_review(update, context)
        return
    is_question = (
        "؟" in text
        or "?" in text
        or bool(re.match(r"^\s*(?:شلون|كيف|شنو|ما\s+هو|ليش|منو)\b", text))
    )
    if (
        not is_question
        and ("امتحان" in text or "اختبار" in text)
        and any(k in low for k in ("اختيار من متعدد", "اختيار من المتعدد", "mcq"))
        and not is_image_request(text)
    ):
        topic = re.sub(
            r"(?<![\u0621-\u064AA-Za-z])"
            r"(?:سويلي|سولي|سوي|اعملي|اعمل|اريد|أريد|عطني|اعطني|امتحان|اختبار|"
            r"اختيار من المتعدد|اختيار من متعدد|mcq|عن|في|لي|بموضوع)"
            r"(?![\u0621-\u064AA-Za-z])",
            " ",
            text,
            flags=re.I,
        )
        topic = re.sub(r"\s+", " ", topic).strip(" :،,-.") or text
        context.args = topic.split()
        await cmd_exam(update, context)
        return
    if (
        not is_question
        and "pdf" in low
        and not is_image_request(text)
        and any(
            k in text
            for k in ("ملخص", "ملف", "سوي", "سويلي", "اعمل", "اعملي", "اريد", "أريد", "طلع", "حول")
        )
    ):
        context.args = text.split()
        await cmd_pdf(update, context)
        return
    if is_image_request(text):
        ref = msg.reply_to_message
        if ref is not None and getattr(ref, "photo", None):
            await improve_photo(update, context, ref.photo[-1].file_id)
            return
        if ref is not None and getattr(ref, "document", None) and (
            ref.document.mime_type or ""
        ).startswith("image/"):
            await improve_photo(update, context, ref.document.file_id)
            return
        prompt = clean_image_prompt(text)
        await typing(context, msg.chat_id)
        if text_image.looks_like_text_card(text) or text_image.looks_like_text_card(prompt):
            if await text_image.text_card_from_request(msg, text):
                add_history(msg.chat_id, "user", text[:2000])
                add_history(msg.chat_id, "model", "[صورة نص مرسوم]")
                return
        if len(prompt.split()) < 2:
            await msg.reply_text(
                "اكتبلي شنو تريد بالصورة بالضبط 🎨\n"
                "أو رُد على صورة بـ «حسّنها» وأنا أسوي نسخة أحسن منها"
            )
            return
        if _AR_RE.search(prompt) and await _arabic_overlay_image(msg, prompt):
            add_history(msg.chat_id, "user", text[:2000])
            add_history(msg.chat_id, "model", "[صورة مع كتابة عربية]")
            return
        if await image_studio.send_image(msg, update.effective_user.id, prompt):
            add_history(msg.chat_id, "user", text[:2000])
            add_history(msg.chat_id, "model", "[صورة مولّدة]")
        return
    if (
        not is_question
        and len(text) < 300
        and any(k in text for k in ("ملخص", "لخص", "تلخيص"))
    ):
        if msg.reply_to_message and msg.reply_to_message.text and len(text.split()) <= 3:
            context.args = []
        else:
            context.args = text.split()
        await cmd_sum(update, context)
        return
    _cid = msg.chat_id
    _strict_on = STRICT_DOC.get(_cid)
    if _strict_on is None:
        _strict_on = _strict_load(_cid)
        STRICT_DOC[_cid] = _strict_on
    if _strict_on:
        if not DOC_CACHE.get(_cid):
            saved = load_doc_state(_cid)
            if saved:
                DOC_CACHE[_cid] = saved[0]
                if saved[1]:
                    RICH_CACHE[_cid] = saved[1]
        if DOC_CACHE.get(_cid):
            await typing(context, _cid)
            doc_txt = DOC_CACHE[_cid]
            note_long = ""
            if len(doc_txt) > 200000:
                doc_txt = doc_txt[:200000]
                note_long = "\n(الملزمة طويلة فشملت أول 200 ألف حرف فقط؛ إذا الجواب مو بهاي الأجزاء اذكر ذلك.)"
            try:
                strict_ans = await gemini_generate(
                    [
                        {
                            "role": "user",
                            "parts": [
                                {
                                    "text": "نص الملزمة:\n"
                                    + doc_txt
                                    + note_long
                                    + "\n\nسؤال الطالب: "
                                    + text[:1500]
                                }
                            ],
                        }
                    ],
                    system=STRICT_DOC_PROMPT,
                    max_tokens=2048,
                    chat_id=None,
                )
            except Exception as e:
                record_error("strict", str(e))
                strict_ans = f"ما كدرت أجاوب: {e}"
            add_history(_cid, "user", text[:2000])
            add_history(_cid, "model", strict_ans[:4000])
            await _reply_chunks(msg, _final_clean(strict_ans)[:4000])
            return

    await typing(context, msg.chat_id)
    reply_ctx = await build_reply_context(update, context)
    text_part = text[:4000]
    room = max(0, 4000 - len(text_part))
    ctx_part = reply_ctx[:room] if room >= 300 else ""
    full_text = (ctx_part + text_part) if ctx_part else text_part
    try:
        await chat_reply_stream(msg, msg.chat_id, [{"text": full_text}], full_text[:2000])
    except Exception as e:
        record_error("chat", str(e))
        await msg.reply_text(f"صار خطأ: {e}")
        return


async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    if over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    msg = update.message
    caption = (msg.caption or "").strip()
    if caption and any(k in caption for k in ("جدول", "مثله", "مثلها", "مثل هذه")):
        if await table_image.table_from_photo(update, context, msg):
            return
    if caption and is_image_request(caption):
        extra = clean_image_prompt(caption)
        await improve_photo(update, context, msg.photo[-1].file_id, extra if len(extra.split()) >= 2 else "")
        return
    pending = PENDING.pop(msg.chat_id, None)
    instr = caption
    if pending:
        want = {
            "plan": "اعمل خطة مراجعة من المواد والتواريخ الموجودة بهذه الصورة.",
            "flashcards": "اعمل بطاقات مراجعة من محتوى هذه الصورة.",
            "exam": "اعمل امتحان تجريبي من محتوى هذه الصورة.",
            "file": "لخص محتوى هذه الصورة كملاحظات دراسة.",
            "pdf": "لخص محتوى هذه الصورة كملاحظات دراسة.",
            "quiz": "اعمل اختبار سريع من محتوى هذه الصورة.",
            "img": "حوّل هذه الصورة إلى وصف مناسب.",
        }.get(pending, "")
        instr = (want + " " + caption).strip()
    await typing(context, msg.chat_id)
    try:
        photo = msg.photo[-1]
        tg_file = await context.bot.get_file(photo.file_id)
        data = bytes(await tg_file.download_as_bytearray())
        b64 = base64.b64encode(data).decode("ascii")
        parts = [
            {"inlineData": {"mimeType": "image/jpeg", "data": b64}},
            {
                "text": instr
                or "اشرح/لخص محتوى هذه الصورة بلغة المستخدم للدراسة."
            },
        ]
        answer = await vision_reply(
            msg.chat_id, parts, caption or "[صورة]"
        )
    except Exception as e:
        record_error("photo", str(e))
        await msg.reply_text(f"ما كدرت أقرا الصورة: {e}")
        return
    await reply_long(msg, answer)


DOC_CACHE: dict[int, str] = {}
DOC_LANG: dict[int, str] = {}

LANG_STR = {
    "ar": "باللغة العربية",
    "en": "باللغة الإنجليزية فقط English",
    "both": (
        "باللغتين معاً سطراً بسطر: اكتب كل سطر أو نقطة بالإنجليزية أولاً، "
        "ثم مباشرة في السطر الذي يليه ترجمتها العربية، وهكذا لكل الأسئلة والخيارات والعناوين، "
        "بحيث تكون الترجمة العربية جوا النص الإنجليزي مباشرة ولا تجمع لغة في قسم منفصل عن الأخرى"
    ),
}

LANG_NAMES = {"ar": "العربية", "en": "English", "both": "عربي + English"}

NOTES_FROM_FILE = (
    "اعمل من محتوى الملف التالي ملخصاً/ملاحظات مفصلة ومنظمة {lang} تغطي كل أفكار الملف وفقره. "
    "اجعلها غنية ومتنوعة بأشكال العرض المناسبة للسياق: "
    "عناوين رئيسية تبدأ بـ # وعناوين فرعية تبدأ بـ ##، ونقاط تبدأ بـ -, "
    "وجداول عندما تكون المقارنة مناسبة بهذا الشكل بالضبط: "
    "| العمود الأول | العمود الثاني |\n|---|---|\n| قيمة | قيمة |، "
    "وأسهم ← للتسلسل أو السبب والنتيجة (مثل: السبب ← النتيجة)، "
    "وخريطة ذهنية نصية تحت عنوان # خريطة ذهنية: كل فرع رئيسي بسطر يبدأ بعلامة ثم "
    "الأفرع الفرعية في سطور تالية تبدأ بمسافات (مثلاً فرع ثم ثلاث مسافات ثم تفصيله). "
    "وبدون أي تنسيق ماركداون مثل ** أو *، وبدون أي حديث عن الملفات أو نسخ ولصق، "
    "ولا تكتب اسم المؤلف أو الدكتور أو الجامعة أو رقم المحاضرة. "
    "محتوى الملف:\n\n"
)

MCQ_FROM_FILE = (
    "اعمل من محتوى الملف التالي امتحان اختيار من متعدد (MCQ) شامل {lang}. "
    "وزّع الأسئلة على كل أقسام الملف وغطّ كل الأفكار المهمة، واجعل عددها بين 25 و40 سؤالاً. "
    "اتبع هذا الشكل بالضبط:\n"
    "# امتحان MCQ\n"
    "1. نص السؤال\n"
    "A) الخيار الأول\n"
    "B) الخيار الثاني\n"
    "C) الخيار الثالث\n"
    "D) الخيار الرابع\n"
    "(سطر فارغ)\n"
    "2. نص السؤال الثاني\n"
    "A) ...\n"
    "...\n"
    "وبعد كل الأسئلة:\n"
    "# نموذج الأجوبة\n"
    "1. B\n"
    "2. A\n"
    "قواعد مهمة:\n"
    "- إذا كان السؤال بالإنجليزية فاكتب خياراته A) B) C) D)، "
    "وإذا كان السؤال بالعربية فاكتب خياراته أ) ب) ج) د).\n"
    "- في وضع الترجمة (إنجليزي ثم عربي): ترجم نص السؤال فقط وضع السطر العربي تحته. "
    "أما الخيارات A) B) C) D) فاكتبها بالإنجليزية فقط بلا أي ترجمة عربية. "
    "ونموذج الأجوبة يبقى بالحرف فقط (1. B) بلا ترجمة.\n"
    "- ممنوع منعاً باتاً السؤال عن مؤلف الملف أو اسم الدكتور أو الجامعة أو المرحلة "
    "أو رقم المحاضرة أو السنة أو اسم الملف؛ الأسئلة عن المحتوى العلمي فقط، "
    "ولا تكتب اسم المؤلف في أي مكان بالامتحان.\n"
    "- اترك سطراً فارغاً واحداً بين كل سؤال والذي يليه حتى يكون التنسيق مرتباً.\n"
    "- كل خيار في سطر مستقل، لا تكتب أي ** أو *، لا تكتب حديثاً عن الملفات "
    "أو تعليمات نسخ ولصق، ولا تعد نص السؤال في الأجوبة.\n"
    "محتوى الملف:\n\n"
)


FLASHCARDS_FROM_FILE = (
    "اعمل من محتوى الملف التالي 15 بطاقة مراجعة (سؤال وجواب) قصيرة وواضحة {lang} "
    "تغطي أهم أفكار الملف وفقراته، بهذا الشكل:\n"
    "# بطاقات مراجعة\n"
    "1. س: ...\n"
    "ج: ...\n"
    "2. س: ...\n"
    "ج: ...\n"
    "وبدون أي ** أو * وبدون حديث عن الملفات. محتوى الملف:\n\n"
)


RICH_CACHE: dict[int, list] = {}


def _docx_blocks(data: bytes) -> list:
    from docx import Document
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(io.BytesIO(data))
    blocks: list = []
    last_text = ""
    for child in doc.element.body.iterchildren():
        if child.tag == qn("w:p"):
            para = Paragraph(child, doc)
            text = para.text.strip()
            sizes = [r.font.size.pt for r in para.runs if r.font.size and r.text.strip()]
            bold = any(r.bold for r in para.runs if r.text.strip())
            sz = max(sizes) if sizes else 0
            imgs = []
            for blip in child.findall(".//" + qn("a:blip")):
                rid = blip.get(qn("r:embed"))
                if rid and rid in doc.part.related_parts:
                    imgs.append(doc.part.related_parts[rid].blob)
            if text:
                if bold and sz >= 20:
                    blocks.append(("h1", text))
                elif bold and sz >= 13:
                    blocks.append(("h2", text))
                elif bold and len(text) <= 70:
                    blocks.append(("h3", text))
                else:
                    blocks.append(("p", text))
                last_text = text
            for blob in imgs:
                blocks.append(("img", (blob, last_text if len(last_text) <= 90 else "")))
        elif child.tag == qn("w:tbl"):
            tbl = Table(child, doc)
            rows = [[c.text.strip() for c in r.cells] for r in tbl.rows]
            rows = [r for r in rows if any(r)]
            if rows:
                blocks.append(("table", rows))
    return blocks


def _pdf_page_images(page) -> list:
    out: list = []
    try:
        for im in page.images:
            if getattr(im, "data", None):
                out.append(im.data)
    except Exception:
        pass
    if out:
        return out
    try:
        res = page.get("/Resources") or {}
        xobjs = res.get("/XObject") or {}
        for _name, ref in xobjs.items():
            try:
                obj = ref.get_object()
                if obj.get("/Subtype") == "/Image":
                    raw = obj.get_data()
                    if raw:
                        out.append(raw)
            except Exception:
                continue
    except Exception:
        pass
    return out


def _looks_like_heading(line: str) -> bool:
    if len(line) > 60 or not line:
        return False
    if line.endswith((".", ":", ";", "?", "!")):
        return False
    return not line.startswith(("•", "-", "*", "|"))


def _pdf_blocks(data: bytes) -> list:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    blocks: list = []
    last_text = ""
    for page in reader.pages:
        text = repair_mojibake((page.extract_text() or "").strip())
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            if _looks_like_heading(line):
                blocks.append(("h2", line))
            else:
                blocks.append(("p", line))
            last_text = line
        for blob in _pdf_page_images(page):
            blocks.append(("img", (blob, last_text if len(last_text) <= 90 else "")))
    return blocks


def extract_doc_blocks(filename: str, data: bytes) -> list:
    name = (filename or "").lower()
    try:
        if name.endswith(".docx"):
            blocks = _docx_blocks(data)
        elif name.endswith(".pdf") or data[:4] == b"%PDF":
            blocks = _pdf_blocks(data)
        else:
            blocks = [("p", l.strip()) for l in data.decode("utf-8", errors="ignore").splitlines() if l.strip()]
    except Exception:
        log.warning("rich blocks failed", exc_info=True)
        return []
    total_img = sum(len(b[1][0]) for b in blocks if b[0] == "img")
    if total_img > 15 * 1024 * 1024:
        blocks = [b for b in blocks if b[0] != "img"]
    return blocks


def images_blocks(chat_id: int) -> list:
    return [(b[0], b[1][0]) for b in RICH_CACHE.get(chat_id, []) if b[0] == "img"]


def parse_img_markers(notes: str, img_blocks: list) -> list:
    blocks: list = []
    used = set()
    for line in notes.splitlines():
        if not line.strip():
            continue
        parts = re.split(r"\[\[IMG:(\d+)\]\]", line)
        for idx, part in enumerate(parts):
            if idx % 2 == 0:
                t = part.strip()
                if not t:
                    continue
                if t.startswith("##"):
                    blocks.append(("h2", t.lstrip("#").strip()))
                elif t.startswith("#"):
                    blocks.append(("h1", t.lstrip("#").strip()))
                else:
                    blocks.append(("p", t))
            else:
                try:
                    n = int(part)
                except ValueError:
                    continue
                if 1 <= n <= len(img_blocks):
                    used.add(n)
                    blocks.append(("img", img_blocks[n - 1][1]))
    for i, b in enumerate(img_blocks, 1):
        if i not in used:
            blocks.append(("img", b[1]))
    return blocks


def build_rich_docx(blocks: list) -> str:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    try:
        doc.styles["Normal"].font.name = "Arial"
        doc.styles["Normal"].font.size = Pt(11.5)
    except Exception:
        pass
    sec = doc.sections[0]
    sec.left_margin = Cm(1.9)
    sec.right_margin = Cm(1.9)
    sec.top_margin = Cm(1.7)
    sec.bottom_margin = Cm(1.7)
    for kind, val in blocks:
        if kind in ("h1", "h2", "h3"):
            level = {"h1": 1, "h2": 2, "h3": 3}[kind]
            doc.add_heading(str(val), level=level)
            para = doc.paragraphs[-1]
            rgb = DOCX_HEADING_COLORS.get(level)
            if rgb:
                for run in para.runs:
                    run.font.color.rgb = RGBColor(*rgb)
        elif kind == "p":
            para = doc.add_paragraph(str(val))
            para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        elif kind == "img":
            blob, _cap = (val if isinstance(val, tuple) else (val, ""))
            fd, tmp = tempfile.mkstemp(suffix=".png")
            os.close(fd)
            try:
                with open(tmp, "wb") as fh:
                    fh.write(blob)
                doc.add_picture(tmp, width=Cm(15.5))
                doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
            except Exception:
                pass
            finally:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        elif kind == "table":
            rows = val
            ncol = max(len(r) for r in rows)
            table = doc.add_table(rows=0, cols=ncol)
            try:
                table.style = "Light Grid Accent 1"
            except Exception:
                pass
            for ri, row in enumerate(rows):
                cs = table.add_row().cells
                for ci in range(ncol):
                    cs[ci].text = row[ci] if ci < len(row) else ""
                    if ri == 0:
                        for para in cs[ci].paragraphs:
                            for run in para.runs:
                                run.bold = True
    fd, path = tempfile.mkstemp(suffix=".docx")
    os.close(fd)
    doc.save(path)
    return path


async def build_rich_pdf(blocks: list) -> str:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image as RLImage
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    ok = await _ensure_pdf_font()
    if ok:
        pdfmetrics.registerFont(TTFont("Amiri", PDF_FONT_PATH))

    def shape(s: str) -> str:
        try:
            import arabic_reshaper
            from bidi.algorithm import get_display

            return get_display(arabic_reshaper.reshape(s))
        except Exception:
            return s

    def esc(s: str) -> str:
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    font = "Amiri" if ok else "Helvetica"
    styles = getSampleStyleSheet()
    st = {
        "h1": ParagraphStyle("h1", parent=styles["Heading1"], fontName=font, alignment=2,
                             fontSize=18, leading=26, textColor=colors.HexColor("#17365D")),
        "h2": ParagraphStyle("h2", parent=styles["Heading2"], fontName=font, alignment=2,
                             fontSize=14.5, leading=22, textColor=colors.HexColor("#0F6B78")),
        "h3": ParagraphStyle("h3", parent=styles["Heading3"], fontName=font, alignment=2,
                             fontSize=12.5, leading=19, textColor=colors.HexColor("#5B3A8E")),
        "p": ParagraphStyle("p", parent=styles["BodyText"], fontName=font, alignment=2,
                            fontSize=11.5, leading=19),
    }
    cell = ParagraphStyle("c", parent=styles["BodyText"], fontName=font, alignment=1,
                          fontSize=10, leading=15)
    cell_head = ParagraphStyle("ch", parent=cell, textColor=colors.HexColor("#FFFFFF"))
    capst = ParagraphStyle("cap", parent=styles["BodyText"], fontName=font, alignment=2,
                           fontSize=9, leading=14, textColor=colors.HexColor("#666666"))
    W = A4[0] - 3.8 * cm - 12
    story = []
    for kind, val in blocks:
        if kind in ("h1", "h2", "h3", "p"):
            story.append(Paragraph(rtl_markup(str(val), st[kind], W - 14), st[kind]))
            story.append(Spacer(1, 3 if kind == "p" else 6))
        elif kind == "img":
            blob, cap = (val if isinstance(val, tuple) else (val, ""))
            try:
                reader = ImageReader(io.BytesIO(blob))
                iw, ih = reader.getSize()
                w = 16 * cm
                h = w * ih / iw if iw else 9 * cm
                if h > 20 * cm:
                    h = 20 * cm
                    w = h * iw / ih
                story.append(RLImage(ImageReader(io.BytesIO(blob)), width=w, height=h))
                if cap:
                    story.append(Paragraph(rtl_markup(str(cap), capst, W - 14), capst))
                story.append(Spacer(1, 8))
            except Exception:
                pass
        elif kind == "table":
            rows = val
            ncol = max(len(r) for r in rows)
            data = []
            for ri, r in enumerate(rows):
                data.append([
                    Paragraph(rtl_markup(r[c], cell_head if ri == 0 else cell, W / ncol - 16) if c < len(r) and r[c] else "",
                              cell_head if ri == 0 else cell)
                    for c in range(ncol)
                ])
            tbl = Table(data, colWidths=[W / ncol] * ncol, repeatRows=1)
            tbl.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#9AA7B4")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17365D")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(tbl)
            story.append(Spacer(1, 8))
    fd, path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)

    def _pagenum(canv, doc):
        try:
            canv.saveState()
            canv.setFont("Helvetica", 9)
            canv.drawCentredString(A4[0] / 2, 1.1 * cm, str(doc.page))
            canv.restoreState()
        except Exception:
            pass

    doc = SimpleDocTemplate(path, pagesize=A4, rightMargin=1.9 * cm, leftMargin=1.9 * cm,
                            topMargin=1.7 * cm, bottomMargin=1.7 * cm)
    async with PDF_LOCK:
        await asyncio.to_thread(
            doc.build, story or [Spacer(1, 10)], onFirstPage=_pagenum, onLaterPages=_pagenum
        )
    return path


def doc_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📕 ملخص PDF", callback_data="d:pdf"),
                InlineKeyboardButton("📄 ملخص Word", callback_data="d:word"),
            ],
            [
                InlineKeyboardButton("🎯 MCQs Word", callback_data="d:mcq"),
                InlineKeyboardButton("🎯 MCQs PDF", callback_data="d:mcpdf"),
            ],
            [
                InlineKeyboardButton("📕+🎯 الاثنين PDF", callback_data="d:bothpdf"),
                InlineKeyboardButton("📄+🎯 الاثنين Word", callback_data="d:bothword"),
            ],
            [
                InlineKeyboardButton("📕+📄 ملخص PDF+Word", callback_data="d:nb"),
                InlineKeyboardButton("💬 ملخص بالشات", callback_data="d:sum"),
            ],
            [
                InlineKeyboardButton("📌 من الملزمة فقط", callback_data="d:strict"),
            ],
            [
                InlineKeyboardButton("🃏 بطاقات Word", callback_data="d:fcw"),
                InlineKeyboardButton("🃏 بطاقات PDF", callback_data="d:fcpdf"),
            ],
            [
                InlineKeyboardButton("🖼 نسخة منسقة Word", callback_data="d:richw"),
                InlineKeyboardButton("🖼 نسخة منسقة PDF", callback_data="d:richpdf"),
            ],
            [
                InlineKeyboardButton("✨ منسق + تحسين AI", callback_data="d:richai"),
            ],
            [
                InlineKeyboardButton("🌐 العربية", callback_data="d:lang_ar"),
                InlineKeyboardButton("🌐 English", callback_data="d:lang_en"),
                InlineKeyboardButton("🌐 عربي+English", callback_data="d:lang_both"),
            ],
        ]
    )


async def _reply_document(msg, path: str, filename: str, caption: str) -> None:
    last_err = None
    for attempt in range(3):
        try:
            with open(path, "rb") as fh:
                await msg.reply_document(document=fh, filename=filename, caption=caption)
            return
        except Exception as e:
            last_err = e
            await asyncio.sleep(2 * (attempt + 1))
    raise last_err if last_err else RuntimeError("send failed")


async def _send_docx(msg, notes: str, filename: str, caption: str) -> None:
    path = await asyncio.to_thread(build_docx, notes)
    try:
        await _reply_document(msg, path, filename, caption)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


async def _send_pdf(msg, notes: str, filename: str = "AI_ADM_Notes.pdf", caption: str = "ملخص الملف PDF جاهز 📄") -> None:
    path = await build_pdf_pro(notes)
    try:
        await _reply_document(msg, path, filename, caption)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


DOC_ACTIONS = {
    # action: (notes_format, mcq_format)  format: pdf | docx | chat | both | None
    "pdf": ("pdf", None),
    "word": ("docx", None),
    "nb": ("both", None),
    "sum": ("chat", None),
    "mcq": (None, "docx"),
    "mcpdf": (None, "pdf"),
    "bothpdf": ("pdf", "pdf"),
    "bothword": ("docx", "docx"),
    "both": ("pdf", "docx"),
}


async def _set_menu_text(msg, text: str, kb=None) -> None:
    try:
        await msg.edit_text(text, reply_markup=kb)
    except Exception as e:
        if "not modified" in str(e).lower():
            return
        if kb is not None:
            await msg.reply_text(text, reply_markup=kb)


STRICT_DOC: dict[int, bool] = {}


def _strict_load(chat_id: int) -> bool:
    try:
        conn = _db()
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
            row = conn.execute(
                "SELECT v FROM meta WHERE k = ?", (f"strict:{chat_id}",)
            ).fetchone()
            return bool(row and str(row[0]) == "1")
        finally:
            conn.close()
    except Exception:
        return False


def _strict_save(chat_id: int, val: bool) -> None:
    try:
        conn = _db()
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
            if val:
                conn.execute(
                    "INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)",
                    (f"strict:{chat_id}", "1"),
                )
            else:
                conn.execute("DELETE FROM meta WHERE k = ?", (f"strict:{chat_id}",))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass
STRICT_DOC_PROMPT = (
    "أنت مساعد دراسة. اجِب عن سؤال الطالب اعتماداً على نص الملزمة المرفقة فقط. "
    "إذا المعلومة غير موجودة في الملزمة كول بصراحة: «هذه المعلومة غير موجودة في الملزمة» "
    "ولا تخمّن ولا تضيف من خارج النص. رد بالعربية بإيجاز."
)


async def run_doc_action(msg, action: str) -> None:
    chat_id = msg.chat_id
    if action == "strict":
        if STRICT_DOC[chat_id] if chat_id in STRICT_DOC else _strict_load(chat_id):
            STRICT_DOC.pop(chat_id, None)
            _strict_save(chat_id, False)
            await _set_menu_text(
                msg, "✅ رجع الوضع العادي — أجاوبك من كل مصادر المعرفة.", doc_menu_kb()
            )
        else:
            STRICT_DOC[chat_id] = True
            _strict_save(chat_id, True)
            await _set_menu_text(
                msg,
                "📌 وضع «من الملزمة فقط» شغال — اسألني أي شي من هذا الملف وأجاوبك منه حصراً، "
                "وإذا المعلومة مو موجودة أكلك بصراحة. اضغط الزر مرة ثانية للإلغاء.",
                doc_menu_kb(),
            )
        return
    if action.startswith("lang_"):
        lang = action[5:]
        if lang in LANG_STR:
            DOC_LANG[chat_id] = lang
            saved_lang = load_doc_state(chat_id)
            if saved_lang:
                save_doc_state(chat_id, saved_lang[0], saved_lang[1], lang)
            await _set_menu_text(
                msg,
                f"وصلني ملفك ✅ اللغة الحالية: {LANG_NAMES[lang]}\n"
                "شنو تريد أسوي بيه؟ اختار من الأزرار:",
                doc_menu_kb(),
            )
        return
    text = DOC_CACHE.get(chat_id, "")
    if not text:
        saved = load_doc_state(chat_id)
        if saved:
            text, blocks_saved, lang_saved = saved
            DOC_CACHE[chat_id] = text
            if blocks_saved:
                RICH_CACHE[chat_id] = blocks_saved
            if chat_id not in DOC_LANG:
                DOC_LANG[chat_id] = lang_saved
    if not text:
        await msg.reply_text("الملف صار قديم — دزه مرة ثانية وأختارلك.")
        return
    if len(text) > CHUNK_CHARS:
        condensed = COND_CACHE.get(chat_id)
        if not condensed:
            await _set_menu_text(msg, "⏳ الملف طويل — أقسّمه وألخّص كل جزء...")
            try:
                condensed = await condense_text(chat_id, text)
            except GeminiError as e:
                record_error("doc-chunk", str(e))
                await msg.reply_text(str(e))
                return
            COND_CACHE[chat_id] = condensed
            if len(COND_CACHE) > 30:
                COND_CACHE.pop(next(iter(COND_CACHE)))
        text = condensed
    lang = DOC_LANG.get(chat_id, "ar")
    lang_str = LANG_STR.get(lang, LANG_STR["ar"])
    if action == "richai":
        await _set_menu_text(msg, f"⏳ أحسّن النص مع الصور ({LANG_NAMES.get(lang, 'العربية')})...")
        imgs = [b for b in RICH_CACHE.get(chat_id, []) if b[0] == "img"]
        img_list = "\n".join(
            f"IMG:{i} — {(b[1][1] or 'صورة توضيحية').strip()[:120]}"
            for i, b in enumerate(imgs, 1)
        )
        prompt = NOTES_FROM_FILE.format(lang=lang_str) + text
        if img_list:
            prompt += (
                "\n\nالصور المتوفرة من الملف الأصلي (خذها منه ولا تسأل عن توليد صور):\n"
                + img_list
                + "\nضع علامة [[IMG:n]] في السطر المناسب من الملخص مباشرة بعد الفقرة أو العنوان "
                "الذي تشرحه كل صورة، ولا تترك أي صورة بلا مكان ولا تجمع الصور في النهاية، "
                "ولا تضف قسم باسم صور."
            )
        try:
            notes = await gemini_generate(
                [{"role": "user", "parts": [{"text": prompt}]}],
                max_tokens=6000,
                chat_id=chat_id,
            )
        except Exception as e:
            record_error("doc-richai", str(e))
            await msg.reply_text(f"ما كدرت أحسّن النص: {e}")
            return
        blocks = parse_img_markers(notes, imgs)
        try:
            path = await asyncio.to_thread(build_rich_docx, blocks)
            try:
                await _reply_document(msg, path, "AI_ADM_Smart.docx",
                                      "النسخة المحسّنة بالذكاء الاصطناعي + صور الملف ✨")
            finally:
                try:
                    os.unlink(path)
                except OSError:
                    pass
        except Exception as e:
            await msg.reply_text(f"ما كدرت أسوي الملف: {e}")
        return
    if action in ("richw", "richpdf"):
        blocks = RICH_CACHE.get(chat_id)
        if not blocks:
            await msg.reply_text("الملف صار قديم — دزه مرة ثانية وأختارلك.")
            return
        await _set_menu_text(msg, "⏳ أجهز النسخة المنسقة بالصور والجداول...")
        try:
            if action == "richpdf":
                path = await build_rich_pdf(blocks)
                fname, cap = "AI_ADM_Rich.pdf", "النسخة المنسقة PDF جاهزة 🖼"
            else:
                path = await asyncio.to_thread(build_rich_docx, blocks)
                fname, cap = "AI_ADM_Rich.docx", "النسخة المنسقة Word جاهزة 🖼"
            try:
                await _reply_document(msg, path, fname, cap)
            finally:
                try:
                    os.unlink(path)
                except OSError:
                    pass
        except Exception as e:
            await msg.reply_text(f"ما كدرت أسوي النسخة المنسقة: {e}")
        return
    if action in ("fcw", "fcpdf"):
        await _set_menu_text(msg, f"⏳ اشتغل على البطاقات ({LANG_NAMES.get(lang, 'العربية')})...")
        try:
            fc = await gemini_generate(
                [{"role": "user", "parts": [{"text": FLASHCARDS_FROM_FILE.format(lang=lang_str) + text}]}],
                max_tokens=4000,
                chat_id=chat_id,
            )
        except Exception as e:
            record_error("doc-flashcards", str(e))
            await msg.reply_text(f"ما كدرت أسوي البطاقات: {e}")
            return
        try:
            if action == "fcpdf":
                await _send_pdf(msg, fc, "AI_ADM_Flashcards.pdf", "بطاقات المراجعة PDF جاهزة 🃏")
            else:
                await _send_docx(msg, fc, "AI_ADM_Flashcards.docx", "بطاقات المراجعة جاهزة 🃏")
        except Exception as e:
            await msg.reply_text(f"ما كدرت أسوي ملف البطاقات: {e}")
        return
    notes_fmt, mcq_fmt = DOC_ACTIONS.get(action, (None, None))
    await _set_menu_text(msg, f"⏳ اشتغل عليه ({LANG_NAMES.get(lang, 'العربية')})...")
    if notes_fmt:
        try:
            notes = await gemini_generate(
                [{"role": "user", "parts": [{"text": NOTES_FROM_FILE.format(lang=lang_str) + text}]}],
                max_tokens=6000,
                chat_id=chat_id,
            )
        except Exception as e:
            record_error("doc-notes", str(e))
            await msg.reply_text(f"ما كدرت ألخص الملف: {e}")
            notes = ""
        if notes:
            if notes_fmt == "chat":
                await msg.reply_text(notes[:3900])
            if notes_fmt in ("pdf", "both"):
                try:
                    await _send_pdf(msg, notes)
                except Exception as e:
                    await msg.reply_text(f"ما كدرت أسوي الـ PDF: {e}")
            if notes_fmt in ("docx", "both"):
                try:
                    await _send_docx(msg, notes, "AI_ADM_Notes.docx", "ملاحظاتك جاهزة 📄")
                except Exception as e:
                    await msg.reply_text(f"ما كدرت أسوي ملف Word: {e}")
    if mcq_fmt:
        try:
            qs = await gemini_generate(
                [{"role": "user", "parts": [{"text": MCQ_FROM_FILE.format(lang=lang_str) + text}]}],
                max_tokens=8000,
                chat_id=chat_id,
            )
            qs = clean_answer_key(qs)
            if lang == "both":
                qs = strip_bilingual_options(qs)
        except Exception as e:
            record_error("doc-mcq", str(e))
            await msg.reply_text(f"ما كدرت أسوي الـ MCQ: {e}")
            qs = ""
        if qs:
            if mcq_fmt == "pdf":
                try:
                    await _send_pdf(msg, qs, "AI_ADM_MCQ.pdf", "امتحان الـ MCQ PDF جاهز 📝")
                except Exception as e:
                    await msg.reply_text(f"صار خلل أثناء إرسال ملف الـ MCQ، جرب مرة ثانية: {e}")
            else:
                try:
                    await _send_docx(msg, qs, "AI_ADM_MCQ.docx", "امتحان الـ MCQ جاهز 📝")
                except Exception as e:
                    await msg.reply_text(f"صار خلل أثناء إرسال ملف الـ MCQ، جرب مرة ثانية: {e}")


async def pdf_vision_text(data: bytes) -> str:
    try:
        return await gemini_generate(
            [{"role": "user", "parts": [
                {"inlineData": {"mimeType": "application/pdf", "data": base64.b64encode(data).decode()}},
                {"text": "استخرج نص هذا الملف كاملاً كما هو، حافظ على العناوين والترقيم، باللغة الأصلية، بلا أي تعليق منك."},
            ]}],
            max_tokens=8192,
        )
    except Exception as e:
        log.warning("pdf vision failed: %s", e)
        return ""


async def on_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    if over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    msg = update.message
    doc = msg.document
    if doc is None:
        return
    if doc.file_size and doc.file_size > MAX_FILE_MB * 1024 * 1024:
        await msg.reply_text("الملف أكبر من 20 ميغا وهذا حد تلغرام نفسه للبوتات.")
        return
    await typing(context, msg.chat_id)
    try:
        tg_file = await context.bot.get_file(doc.file_id)
        data = bytes(await tg_file.download_as_bytearray())
        text = await asyncio.to_thread(extract_text, doc.file_name or "", data)
    except Exception as e:
        record_error("document", str(e))
        await msg.reply_text(f"ما كدرت أقرا الملف: {e}")
        return
    if len(text.strip()) < 50 and (
        (doc.file_name or "").lower().endswith(".pdf") or data[:4] == b"%PDF"
    ) and len(data) <= 14 * 1024 * 1024:
        await msg.reply_text("📄 الملف صور ممسوحة — أقراه بالرؤية، انتظر شوية...")
        text = await pdf_vision_text(data)
    if not text.strip():
        await msg.reply_text("الملف ما بيه نص أقراه (يمكن صور ممسوحة).")
        return
    if len(text) > MAX_DOC_CHARS:
        await msg.reply_text(
            f"⚠️ الملف طويل جداً: راح أقرا أول {MAX_DOC_CHARS * 100 // len(text)}% منه فقط. قسّمه حتى ما يضيع شي."
        )
    clipped = text[:MAX_DOC_CHARS]
    DOC_CACHE[msg.chat_id] = clipped
    COND_CACHE.pop(msg.chat_id, None)
    if len(DOC_CACHE) > 50:
        DOC_CACHE.pop(next(iter(DOC_CACHE)))
    RICH_CACHE.pop(msg.chat_id, None)
    try:
        RICH_CACHE[msg.chat_id] = await asyncio.to_thread(extract_doc_blocks, doc.file_name or "", data)
        if len(RICH_CACHE) > 20:
            RICH_CACHE.pop(next(iter(RICH_CACHE)))
    except Exception:
        log.warning("rich cache failed", exc_info=True)
    try:
        save_doc_state(
            msg.chat_id,
            clipped,
            RICH_CACHE.get(msg.chat_id, []),
            DOC_LANG.get(msg.chat_id, "ar"),
        )
    except Exception:
        log.warning("save doc state failed", exc_info=True)
    cap = (msg.caption or "").strip().lower()
    action = None
    if "pdf" in cap:
        if any(k in cap for k in ("mcq", "امتحان", "اختيار")):
            action = "bothpdf"
        else:
            action = "pdf"
    elif any(k in cap for k in ("mcq", "امتحان", "اختيار من متعدد")):
        action = "mcq"
    elif any(k in cap for k in ("ملخص", "لخص", "تلخيص")):
        action = "sum"
    if action:
        await run_doc_action(msg, action)
        return
    await msg.reply_text(
        f"وصلني ملفك ✅ اللغة الحالية: {LANG_NAMES.get(DOC_LANG.get(msg.chat_id, 'ar'), 'العربية')}\n"
        "شنو تريد أسوي بيه؟ اختار من الأزرار:\n"
        "(اللغة تتغير من الأزرار تحت — والاختيار هنا يعدّل نفس هالرسالة ولا يدز رسائل جديدة)\n"
        "وباقي أوامرك شغالة: /sum /pdf /exam /file /quiz",
        reply_markup=doc_menu_kb(),
    )


# --------------------------------------------------------------------------
# health server
# --------------------------------------------------------------------------

async def _health_server() -> None:
    port = int(os.environ.get("PORT") or 0)
    if not port:
        return

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await asyncio.wait_for(reader.read(1024), timeout=5)
        except Exception:
            pass
        try:
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n"
                b"Content-Length: 2\r\nConnection: close\r\n\r\nOK"
            )
            await writer.drain()
        finally:
            writer.close()

    server = await asyncio.start_server(handle, "0.0.0.0", port)
    log.info("health server listening on :%s", port)
    asyncio.create_task(server.serve_forever())


async def _reminder_loop(application: Application) -> None:
    while True:
        try:
            for rid, chat_id, text in due_reminders():
                try:
                    await application.bot.send_message(chat_id=chat_id, text=f"⏰ تذكير: {text}")
                finally:
                    mark_reminder_sent(rid)
        except Exception:
            log.exception("reminder loop failed")
        await asyncio.sleep(5)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        record_error("handler", repr(context.error)[:400])
    except Exception:
        pass
    log.exception("unhandled error", exc_info=context.error)


WEBAPP_URL = "https://adin199011-gif.github.io/ai-adm-bot/"


_THREAD: contextvars.ContextVar = contextvars.ContextVar("adm_thread", default=None)


async def _capture_thread(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        m = update.effective_message
        tid = getattr(m, "message_thread_id", None) if m else None
        if tid and getattr(m, "is_topic_message", False):
            _THREAD.set(tid)
        else:
            _THREAD.set(None)
    except Exception:
        _THREAD.set(None)


def _wrap_threading(bot) -> None:
    import inspect

    for name in (
        "send_message",
        "send_photo",
        "send_document",
        "send_voice",
        "send_video",
        "send_audio",
        "send_animation",
        "send_poll",
    ):
        orig = getattr(bot, name, None)
        if orig is None:
            continue
        try:
            if "message_thread_id" not in inspect.signature(orig).parameters:
                continue
        except Exception:
            continue

        def make(o):
            async def wrapped(*args, **kwargs):
                if kwargs.get("message_thread_id") is None and _THREAD.get() is not None:
                    kwargs["message_thread_id"] = _THREAD.get()
                return await o(*args, **kwargs)

            return wrapped

        setattr(bot, name, make(orig))


async def _heartbeat_loop() -> None:
    while True:
        try:
            conn = _db()
            try:
                conn.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
                conn.execute(
                    "INSERT OR REPLACE INTO meta (k, v) VALUES ('heartbeat', ?)",
                    (str(time.time()),),
                )
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass
        await asyncio.sleep(60)


async def startup_health_check(app) -> None:
    if not ADMIN_ID:
        return
    conn = _db()
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
        row = conn.execute("SELECT v FROM meta WHERE k = 'heartbeat'").fetchone()
        prev = float(row[0]) if row else 0.0
        conn.execute(
            "INSERT OR REPLACE INTO meta (k, v) VALUES ('heartbeat', ?)",
            (str(time.time()),),
        )
        conn.commit()
    finally:
        conn.close()
    gap = time.time() - prev
    if prev and gap > 90 * 60:
        try:
            await app.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"⚠️ البوت عاد للعمل بعد توقف {int(gap / 60)} دقيقة.",
            )
        except Exception:
            pass


async def _post_init(application: Application) -> None:
    if not WEBHOOK_URL:
        await _health_server()
    try:
        await application.bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(
                text="القائمة", web_app=WebAppInfo(url=WEBAPP_URL)
            )
        )
    except Exception:
        log.warning("set menu button failed", exc_info=True)
    try:
        await application.bot.set_my_commands(
            [
                BotCommand("start", "ابدأ — الأقسام"),
                BotCommand("help", "المساعدة"),
                BotCommand("think", "حل مسألة بالتفكير العميق"),
                BotCommand("compare", "صورة مقارنة بين شيئين"),
                BotCommand("calc", "حاسبة صيدلانية"),
                BotCommand("drug", "بطاقة دواء للمراجعة"),
                BotCommand("teach", "جلسة تعليمية"),
                BotCommand("quiz", "اختبار سريع MCQ"),
                BotCommand("exam", "امتحان تجريبي"),
                BotCommand("review", "راجع أخطاءك"),
                BotCommand("plan", "خطة مراجعة"),
                BotCommand("flashcards", "بطاقات مراجعة"),
                BotCommand("explain", "شرح موضوع"),
                BotCommand("sum", "تلخيص نص أو ملف"),
                BotCommand("file", "ملخص Word"),
                BotCommand("pdf", "ملخص PDF"),
                BotCommand("img", "أنشئ صورة"),
                BotCommand("style", "أسلوب ومقاس الصور"),
                BotCommand("memory", "ما أتذكره عنك"),
                BotCommand("remember", "احفظ معلومة عنك"),
                BotCommand("nudge", "تذكير المراجعة on/off"),
                BotCommand("translate", "ترجمة"),
                BotCommand("remind", "ذكرني"),
                BotCommand("reminders", "تذكيراتي"),
                BotCommand("note", "احفظ ملخص"),
                BotCommand("notes", "ملخصاتي"),
                BotCommand("progress", "تقدمي"),
                BotCommand("length", "طول الرد"),
                BotCommand("model", "النموذج"),
                BotCommand("new", "محادثة جديدة"),
            ]
        )
    except Exception:
        log.warning("set commands failed", exc_info=True)
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            await client.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/setMySettings",
                json={
                    "has_topics_enabled": True,
                    "allows_users_to_create_topics": True,
                    "has_topic_sidebar": True,
                },
            )
    except Exception:
        log.warning("set topics failed", exc_info=True)
    for method, payload in (
        ("setMyDescription", {"description": BOT_DESCRIPTION}),
        ("setMyShortDescription", {"short_description": BOT_SHORT_DESCRIPTION}),
    ):
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                await client.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/{method}", json=payload
                )
        except Exception:
            log.warning("%s failed", method, exc_info=True)
    asyncio.create_task(_reminder_loop(application))
    asyncio.create_task(review_nudge.loop(application))
    asyncio.create_task(_heartbeat_loop())
    try:
        await startup_health_check(application)
    except Exception:
        log.warning("health check failed", exc_info=True)


async def on_web_app_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    wad = getattr(msg, "web_app_data", None)
    data = (wad.data if wad else "").strip().lower()
    if data == "calc":
        PENDING[msg.chat_id] = "calc"
        await msg.reply_text(CALC_USAGE)
        return
    handlers = {
        "quiz": cmd_quiz,
        "review": cmd_review,
        "plan": cmd_plan,
        "flashcards": cmd_flashcards,
        "exam": cmd_exam,
        "help": cmd_help,
        "drug": cmd_drug,
        "compare": cmd_compare,
        "think": cmd_think,
        "calc": cmd_calc,
    }
    handler = handlers.get(data)
    if handler is None:
        await msg.reply_text("اختر زر من القائمة واكتب طلبك هنا.")
        return
    context.args = []
    await handler(update, context)


def main() -> None:
    sys.modules.setdefault("bot", sys.modules[__name__])
    if not BOT_TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set")
    if not GEMINI_API_KEY:
        raise SystemExit("GEMINI_API_KEY is not set")
    app = Application.builder().token(BOT_TOKEN).post_init(_post_init).concurrent_updates(PerChatProcessor()).build()
    try:
        _wrap_threading(app.bot)
    except Exception:
        log.warning("wrap threading failed", exc_info=True)
    app.add_error_handler(on_error)
    app.add_handler(TypeHandler(Update, _capture_thread), group=-10)
    this = sys.modules[__name__]
    image_studio.register(app, this)  # must come before the catch-all on_callback
    review_nudge.register(app, this)
    smart_buttons.register(app, sys.modules[__name__])
    traps.register(app, sys.modules[__name__])
    iq_questions.register(app, sys.modules[__name__])
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("think", cmd_think))
    app.add_handler(CommandHandler("compare", cmd_compare))
    app.add_handler(CommandHandler("calc", cmd_calc))
    app.add_handler(CommandHandler("drug", cmd_drug))
    app.add_handler(CommandHandler("teach", cmd_teach))
    app.add_handler(CommandHandler("stopteach", cmd_stopteach))
    app.add_handler(CommandHandler("usage", cmd_usage))
    app.add_handler(CommandHandler("memory", cmd_memory))
    app.add_handler(CommandHandler("remember", cmd_remember))
    app.add_handler(CommandHandler("forget", cmd_forget))
    app.add_handler(CommandHandler("model", cmd_model))
    app.add_handler(CommandHandler("length", cmd_length))
    app.add_handler(CommandHandler("id", cmd_id))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CommandHandler("users", cmd_users))
    app.add_handler(CommandHandler("chat", cmd_chat))
    app.add_handler(CommandHandler("progress", cmd_progress))
    app.add_handler(CommandHandler("logs", cmd_logs))
    app.add_handler(CommandHandler("topics", cmd_topics))
    app.add_handler(CommandHandler("ban", cmd_ban))
    app.add_handler(CommandHandler("unban", cmd_unban))
    app.add_handler(CommandHandler("poll", cmd_poll))
    app.add_handler(CommandHandler("explain", cmd_explain))
    app.add_handler(CommandHandler("say", cmd_say))
    app.add_handler(CommandHandler("translate", cmd_translate))
    app.add_handler(CommandHandler("new", cmd_new))
    app.add_handler(CommandHandler("sum", cmd_sum))
    app.add_handler(CommandHandler("file", cmd_file))
    app.add_handler(CommandHandler("pdf", cmd_pdf))
    app.add_handler(CommandHandler("img", cmd_img))
    app.add_handler(CommandHandler("table", table_image.cmd_table))
    app.add_handler(CommandHandler("quiz", cmd_quiz))
    app.add_handler(CommandHandler("review", cmd_review))
    app.add_handler(CommandHandler("clearreview", cmd_clearreview))
    app.add_handler(CommandHandler("note", cmd_save))
    app.add_handler(CommandHandler("save", cmd_save))
    app.add_handler(CommandHandler("notes", cmd_notes))
    app.add_handler(CommandHandler("shownote", cmd_shownote))
    app.add_handler(CommandHandler("delnote", cmd_delnote))
    app.add_handler(CommandHandler("plan", cmd_plan))
    app.add_handler(CommandHandler("flashcards", cmd_flashcards))
    app.add_handler(CommandHandler("exam", cmd_exam))
    app.add_handler(CommandHandler("broadcast", cmd_broadcast))
    app.add_handler(CommandHandler("remind", cmd_remind))
    app.add_handler(CommandHandler("reminders", cmd_reminders))
    app.add_handler(MessageHandler(filters.StatusUpdate.WEB_APP_DATA, on_web_app_data))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, on_voice))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.Document.ALL, on_document))
    if WEBHOOK_URL:
        port = int(os.environ.get("PORT") or 10000)
        url = WEBHOOK_URL.rstrip("/") + "/telegram"
        log.info("AI ADM starting (webhook: %s)", url)
        app.run_webhook(
            listen="0.0.0.0",
            port=port,
            url_path="telegram",
            webhook_url=url,
            secret_token=WEBHOOK_SECRET or None,
            allowed_updates=Update.ALL_TYPES,
        )
    else:
        log.info("AI ADM starting (polling, model: %s)", GEMINI_MODEL)
        app.run_polling(allowed_updates=Update.ALL_TYPES, bootstrap_retries=-1)


def run_forever() -> None:
    while True:
        try:
            main()
            return
        except SystemExit:
            raise
        except Exception:
            log.exception("bot crashed, restarting in 10s")
            time.sleep(10)


if __name__ == "__main__":
    run_forever()

# patched: ban+review

# patched: fixes2

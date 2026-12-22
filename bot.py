"""AI ADM — a personal Telegram study assistant bot.

Features: chat with an AI model, summarize text or files (PDF/DOCX/TXT),
create downloadable DOCX study files, and generate images.

Text and vision use the Google Gemini API (free tier); images use
Pollinations (free, no key) by default.

Environment variables:
  TELEGRAM_BOT_TOKEN   required  token from @BotFather
  GEMINI_API_KEY       required  key from https://aistudio.google.com/apikey
  GEMINI_MODEL         optional  default: gemini-3.5-flash-lite
  GEMINI_IMAGE_MODEL   optional  e.g. gemini-3.1-flash-image to use Gemini for images
  POLLINATIONS_URL     optional  template with {prompt}
  ALLOWED_USER_IDS     optional  comma-separated Telegram numeric user ids
  DB_PATH              optional  sqlite path, default: ai_adm.sqlite3
  PORT                 optional  if set, serves a tiny HTTP health check
  WEBHOOK_URL          optional  public base URL; runs a webhook server on PORT
                                 instead of polling (set automatically on Render)
  WEBHOOK_SECRET       optional  secret token for the webhook
"""

from __future__ import annotations

import asyncio
import base64
import io
import logging
import os
import sqlite3
import tempfile
import time
import urllib.parse
from pathlib import Path

import httpx
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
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
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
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
HISTORY_LIMIT = int(os.environ.get("HISTORY_LIMIT", "20"))
MAX_FILE_MB = 20
MAX_TEXT_CHARS = 40000

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

SYSTEM_CHAT = (
    "أنت AI ADM، مساعد دراسي شخصي على تلغرام. أجب بلغة المستخدم (افتراضياً العربية) "
    "بأسلوب واضح ومفيد ومبسط، ورتّب الشرح خطوة بخطوة عند الحاجة. ساعد في الدراسة: "
    "شرح مفاهيم، تلخيص، أسئلة مراجعة، خطط مراجعة، وأفكار تنظيم. اختصر إذا كان السؤال قصيراً "
    "ولا تكتب عناوين كثيرة."
)

HELP_TEXT = """أهلاً بك في AI ADM 🤖 — مساعدك للدراسة.

• أي رسالة عادية: محادثة مع الذكاء الاصطناعي
• /new: بدء محادثة جديدة (مسح السياق)
• /sum: أرسله مع نص، أو رُدّ به على رسالة، لتلخيصها
• /file: مثل /file ملخص قانون العقوبات — يطلعلك ملف Word جاهز
• /img: مثل /img رسمة خلية نبات — يولد صورة
• /id: يعرض رقم حسابك
• /stats و /users و /chat: إحصائيات ومستخدمين ومحادثات (للمالك)

وتكدر ترسل ملف PDF أو DOCX أو TXT وراح ألخصه، أو صورة صفحة كتاب وراح أقراها."""


# --------------------------------------------------------------------------
# storage: per-user conversation history in SQLite
# --------------------------------------------------------------------------

def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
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


# --------------------------------------------------------------------------
# Gemini calls
# --------------------------------------------------------------------------

class GeminiError(RuntimeError):
    pass


async def gemini_generate(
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
    async with httpx.AsyncClient(timeout=180) as client:
        r = await client.post(
            url,
            headers={"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"},
            json=body,
        )
    if r.status_code == 429:
        raise GeminiError("الحصة المجانية اليومية خلصت أو صار ازدحام. جرّب بعد شوية.")
    if r.status_code != 200:
        raise GeminiError(f"خطأ من مزوّد الذكاء الاصطناعي ({r.status_code}): {r.text[:200]}")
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
    return text


async def chat_reply(chat_id: int, user_parts: list[dict], user_note: str) -> str:
    contents = get_history(chat_id) + [{"role": "user", "parts": user_parts}]
    answer = await gemini_generate(contents, system=SYSTEM_CHAT, max_tokens=2048)
    add_history(chat_id, "user", user_note)
    add_history(chat_id, "model", answer)
    return answer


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


async def pollinations_image(prompt: str) -> bytes:
    url = POLLINATIONS_URL.format(prompt=urllib.parse.quote(prompt))
    sep = "&" if "?" in url else "?"
    url = f"{url}{sep}width=1024&height=1024&nologo=true"
    async with httpx.AsyncClient(timeout=180, follow_redirects=True) as client:
        r = await client.get(url)
    if r.status_code != 200 or not r.content:
        raise GeminiError(f"خدمة الصور ردّت ({r.status_code}). جرّب بعد شوية.")
    ctype = r.headers.get("content-type", "")
    if "image" not in ctype:
        raise GeminiError("خدمة الصور ما رجّعت صورة. جرّب بعد شوية.")
    return r.content


async def make_image(prompt: str) -> bytes:
    if GEMINI_IMAGE_MODEL:
        try:
            return await gemini_image(prompt)
        except Exception:
            log.exception("gemini image failed, falling back to pollinations")
    return await pollinations_image(prompt)


# --------------------------------------------------------------------------
# file text extraction and DOCX creation
# --------------------------------------------------------------------------

def extract_text(filename: str, data: bytes) -> str:
    name = (filename or "").lower()
    if name.endswith(".pdf") or data[:4] == b"%PDF":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages = [(p.extract_text() or "") for p in reader.pages]
        return "\n".join(pages).strip()
    if name.endswith(".docx"):
        from docx import Document

        doc = Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return "\n".join(parts).strip()
    return data.decode("utf-8", errors="ignore").strip()


def build_docx(notes: str) -> str:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    doc = Document()
    for raw in notes.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if line.startswith("#"):
            level = min(len(line) - len(line.lstrip("#")), 3)
            text = line.lstrip("#").strip()
            doc.add_heading(text, level=level)
        else:
            p = doc.add_paragraph(line)
            p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    fd, path = tempfile.mkstemp(suffix=".docx")
    os.close(fd)
    doc.save(path)
    return path


# --------------------------------------------------------------------------
# telegram helpers
# --------------------------------------------------------------------------

def allowed(update: Update) -> bool:
    if not ALLOWED_USER_IDS:
        return True
    user = update.effective_user
    return user is not None and user.id in ALLOWED_USER_IDS


async def deny(update: Update) -> None:
    if update.message:
        await update.message.reply_text(
            f"هذا البوت خاص. رقم حسابك: {update.effective_user.id if update.effective_user else '؟'}"
        )


async def typing(context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> None:
    try:
        await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
    except Exception:
        pass


# --------------------------------------------------------------------------
# handlers
# --------------------------------------------------------------------------

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    await update.message.reply_text(HELP_TEXT)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    await update.message.reply_text(HELP_TEXT)


async def cmd_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(str(update.effective_user.id))


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        await update.message.reply_text("هذا الأمر للمالك فقط.")
        return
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
    msg = update.message
    chat_id = msg.chat_id
    text = " ".join(context.args).strip()
    if not text and msg.reply_to_message and msg.reply_to_message.text:
        text = msg.reply_to_message.text
    if not text:
        await msg.reply_text("أرسل /sum مع النص، أو رُد به على رسالة، أو أرسل ملف.")
        return
    await typing(context, chat_id)
    clipped = text[:MAX_TEXT_CHARS]
    try:
        answer = await gemini_generate(
            [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": "لخّص النص التالي بلغة المستخدم، بنقاط قصيرة وواضحة، "
                            "مع الأفكار الرئيسية:\n\n" + clipped
                        }
                    ],
                }
            ],
            max_tokens=2048,
        )
    except Exception as e:
        await msg.reply_text(f"ما كدرت ألخص: {e}")
        return
    await msg.reply_text(answer)


async def cmd_file(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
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
            [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": "اكتب ملاحظات دراسة منظّمة وجاهزة للحفظ عن الموضوع التالي، "
                            "بلغة المستخدم (عربي إن كان عربياً). استخدم عناوين قصيرة تبدأ بـ # "
                            "ونقاط مرتبة. الموضوع:\n\n" + topic[:MAX_TEXT_CHARS]
                        }
                    ],
                }
            ],
            max_tokens=4096,
        )
    except Exception as e:
        await msg.reply_text(f"ما كدرت أجيب المحتوى: {e}")
        return
    path = build_docx(notes)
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


async def cmd_img(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    prompt = " ".join(context.args).strip()
    if not prompt:
        await msg.reply_text("اكتب وصف الصورة بعد الأمر، مثل: /img خلية نبات")
        return
    await typing(context, msg.chat_id)
    try:
        data = await make_image(prompt)
        await msg.reply_photo(photo=data, caption=f"🎨 {prompt}")
    except Exception as e:
        await msg.reply_text(f"ما كدرت أولّد الصورة: {e}")


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    text = (msg.text or "").strip()
    if not text:
        return
    await typing(context, msg.chat_id)
    try:
        answer = await chat_reply(
            msg.chat_id, [{"text": text}], text[:2000]
        )
    except Exception as e:
        await msg.reply_text(f"صار خطأ: {e}")
        return
    await msg.reply_text(answer)


async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    caption = (msg.caption or "").strip()
    await typing(context, msg.chat_id)
    try:
        photo = msg.photo[-1]
        tg_file = await context.bot.get_file(photo.file_id)
        data = bytes(await tg_file.download_as_bytearray())
        b64 = base64.b64encode(data).decode("ascii")
        parts = [
            {"inlineData": {"mimeType": "image/jpeg", "data": b64}},
            {
                "text": caption
                or "اشرح/لخص محتوى هذه الصورة بلغة المستخدم للدراسة."
            },
        ]
        answer = await chat_reply(
            msg.chat_id, parts, caption or "[صورة]"
        )
    except Exception as e:
        await msg.reply_text(f"ما كدرت أقرا الصورة: {e}")
        return
    await msg.reply_text(answer)


async def on_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    doc = msg.document
    if doc is None:
        return
    if doc.file_size and doc.file_size > MAX_FILE_MB * 1024 * 1024:
        await msg.reply_text(f"الملف كبير (الحد {MAX_FILE_MB} ميغا).")
        return
    await typing(context, msg.chat_id)
    try:
        tg_file = await context.bot.get_file(doc.file_id)
        data = bytes(await tg_file.download_as_bytearray())
        text = extract_text(doc.file_name or "", data)
    except Exception as e:
        await msg.reply_text(f"ما كدرت أقرا الملف: {e}")
        return
    if not text.strip():
        await msg.reply_text("الملف ما بيه نص أقراه (يمكن صور ممسوحة).")
        return
    clipped = text[:MAX_TEXT_CHARS]
    try:
        answer = await gemini_generate(
            [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": "لخّص محتوى الملف التالي بلغة المستخدم، بنقاط قصيرة "
                            "مع الأفكار الرئيسية:\n\n" + clipped
                        }
                    ],
                }
            ],
            max_tokens=2048,
        )
    except Exception as e:
        await msg.reply_text(f"ما كدرت ألخص الملف: {e}")
        return
    await msg.reply_text(answer)


# --------------------------------------------------------------------------
# health server for free hosts that expect an open port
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


async def _post_init(application: Application) -> None:
    if not WEBHOOK_URL:
        await _health_server()


def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set")
    if not GEMINI_API_KEY:
        raise SystemExit("GEMINI_API_KEY is not set")
    app = Application.builder().token(BOT_TOKEN).post_init(_post_init).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("id", cmd_id))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CommandHandler("users", cmd_users))
    app.add_handler(CommandHandler("chat", cmd_chat))
    app.add_handler(CommandHandler("new", cmd_new))
    app.add_handler(CommandHandler("sum", cmd_sum))
    app.add_handler(CommandHandler("file", cmd_file))
    app.add_handler(CommandHandler("img", cmd_img))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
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
        app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

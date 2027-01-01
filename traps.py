"""Confusion / exam-trap detector (/traps) for AI ADM."""
from __future__ import annotations

import json
import logging
import re

from telegram.ext import CommandHandler

log = logging.getLogger("ai-adm")

BOT = None

TRAPS_PROMPT = (
    "أنت مدرّس صيدلة وعلوم خبير بأخطاء الطلاب في الامتحانات. "
    "من الموضوع أو النص التالي، استخرج 4 إلى 6 أزواج من أكثر المتشابهات المربكة "
    "(مثل: أسماء أدوية متقاربة، أرقام أو جرعات متقاربة، مصطلحين لاتينيين متشابهين، أو خطوات متسلسلة يُخطئ الطلاب بترتيبها).\n"
    "أعد JSON فقط بهذا الشكل بلا أي شرح أو مقدمات:\n"
    '{"title":"عنوان قصير للموضوع","headers":["اللبس","الفرق بكلمات","مفتاح الحفظ"],'
    '"rows":[["عنصر 1 مقابل عنصر 2","فرق واضح ومختصر","حيلة أو كلمة تذكّر بالفرق"]]}\n'
    "القواعد:\n"
    "- اكتب بنفس لغة الموضوع/النص (إذا كان إنجليزياً فاكتب العناوين: "
    '["Confusion", "Key Difference", "Memory Hook"] والمحتوى بالإنجليزية).\n'
    "- 4 إلى 6 صفوف كحد أقصى، واجعل كل خلية قصيرة ومركزة (3 إلى 12 كلمة) حتى تظهر بوضوح في الجدول.\n"
    "- لا تكتب أي رموز تنسيق مثل ** أو * أو `.\n"
    "- قواعد الدقة: لا تخترع أرقاماً أو جرعات غير مؤكدة.\n\n"
    "الموضوع أو النص:\n\n"
)


def _clean_cell(val) -> str:
    s = str(val or "").replace("**", "").replace("__", "").replace("`", "")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _parse_traps(raw: str) -> dict | None:
    data = BOT._extract_json(raw)
    if data is None and raw:
        i, j = raw.find("["), raw.rfind("]")
        if 0 <= i < j:
            try:
                arr = json.loads(raw[i : j + 1])
                if isinstance(arr, list):
                    data = {"rows": arr}
            except Exception:
                data = None
    if not isinstance(data, dict):
        return None
    raw_rows = data.get("rows") or []
    rows: list[list[str]] = []
    for r in raw_rows:
        if isinstance(r, list):
            cells = [_clean_cell(c) for c in r[:3]]
            while len(cells) < 3:
                cells.append("")
            if any(cells):
                rows.append(cells)
        elif isinstance(r, dict):
            vals = [_clean_cell(v) for v in list(r.values())[:3]]
            while len(vals) < 3:
                vals.append("")
            if any(vals):
                rows.append(vals)
        if len(rows) >= 6:
            break
    if not rows:
        return None
    headers = [_clean_cell(h) for h in (data.get("headers") or [])][:3]
    is_ar = bool(BOT.ARABIC_RE.search(" ".join(rows[0])))
    if len(headers) < 3:
        headers = (
            ["اللبس", "الفرق بكلمات", "مفتاح الحفظ"]
            if is_ar
            else ["Confusion", "Key Difference", "Memory Hook"]
        )
    title = _clean_cell(data.get("title")) or ("متشابهات الامتحان" if is_ar else "Exam Traps")
    return {"title": title[:80], "subtitle": "", "headers": headers, "rows": rows, "footer": ""}


def _format_plain(data: dict) -> str:
    lines = [f"⚠️ {data['title']}", ""]
    h = data["headers"]
    for idx, r in enumerate(data["rows"], 1):
        lines.append(f"{idx}. {h[0]}: {r[0]}")
        if r[1]:
            lines.append(f"   • {h[1]}: {r[1]}")
        if r[2]:
            lines.append(f"   • {h[2]}: {r[2]}")
        lines.append("")
    return "\n".join(lines).strip()


async def cmd_traps(update, context) -> None:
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
            "⚠️ اكتب الموضوع بعد الأمر أو رُد على شرح، مثال:\n"
            "/traps المضادات الحيوية\n"
            "أو رُد على أي رسالة شرح بـ /traps"
        )
        return

    await BOT.typing(context, msg.chat_id)
    try:
        raw = await BOT.gemini_generate(
            [
                {
                    "role": "user",
                    "parts": [{"text": TRAPS_PROMPT + topic[: min(BOT.MAX_TEXT_CHARS, 12000)]}],
                }
            ],
            max_tokens=2048,
            chat_id=msg.chat_id,
        )
        parsed = _parse_traps(raw)
    except Exception as e:
        BOT.record_error("traps", str(e))
        await msg.reply_text(f"ما كدرت أطلّع المتشابهات: {e}")
        return

    if not parsed:
        clean_raw = _clean_cell(raw) if raw else ""
        if clean_raw:
            BOT.add_history(msg.chat_id, "user", "/traps " + topic[:200])
            BOT.add_history(msg.chat_id, "model", clean_raw[:2000])
            await BOT._reply_chunks(msg, clean_raw[:4000])
        else:
            await msg.reply_text("ما كدرت أستخرج متشابهات واضحة، وضّح الموضوع أكثر وجرب مرة ثانية.")
        return

    plain = _format_plain(parsed)
    BOT.add_history(msg.chat_id, "user", "/traps " + topic[:200])
    BOT.add_history(msg.chat_id, "model", plain[:2000])
    try:
        BOT.add_topic("traps", topic[:120])
        BOT.bump_usage(update.effective_user.id, "traps")
    except Exception:
        pass

    sent_img = False
    try:
        import table_image

        await table_image.send_table_image(
            msg, parsed, caption=f"⚠️ {parsed['title']}"[:200]
        )
        sent_img = True
    except Exception as e:
        log.warning("traps table image fallback: %s", e)

    if not sent_img:
        await BOT._reply_chunks(msg, plain[:4000])


def register(app, bot_module) -> None:
    """Register /traps command handler."""
    global BOT
    BOT = bot_module
    app.add_handler(CommandHandler("traps", cmd_traps))

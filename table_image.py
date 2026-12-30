"""Table/schedule image rendering for AI ADM (drawn in code with Amiri font)."""
from __future__ import annotations

import base64
import io
import json
import logging

log = logging.getLogger("ai-adm")

TABLE_VISION_PROMPT = (
    "اقرأ الجدول الموجود في الصورة وأعد JSON فقط بهذا الشكل بالضبط بلا أي شرح أو تنسيق:\n"
    '{"title":"العنوان الرئيسي","subtitle":"العنوان الفرعي",'
    '"headers":["العمود الأيمن","العمود الثاني"],"rows":[["خلية","خلية"]],"footer":"نص أسفل الجدول"}\n'
    "الأعمدة مرتبة من اليمين إلى اليسار كما تقرأها بالعربية، ولا تضف أي معلومة غير موجودة، "
    "وإذا ما موجود عنوان فرعي أو نص أسفل خله فارغ."
)
TABLE_TEXT_PROMPT = (
    "حوّل المحتوى التالي إلى JSON لجدول فقط بهذا الشكل بلا أي شرح:\n"
    '{"title":"...","subtitle":"","headers":["..."],"rows":[["..."]],"footer":""}\n'
    "المحتوى:\n\n"
)


def _ar_shape(s: str) -> str:
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display

        return get_display(arabic_reshaper.reshape(s or ""), base_dir="R")
    except Exception:
        return s or ""


def _extract_json(text: str):
    if not text:
        return None
    t = text.strip()
    i = t.find("{")
    j = t.rfind("}")
    if i < 0 or j < i:
        return None
    try:
        obj = json.loads(t[i:j + 1])
    except Exception:
        return None
    return obj if isinstance(obj, dict) else None


def render_table_png(data: dict) -> bytes:
    import bot

    from PIL import Image, ImageDraw, ImageFont

    title = str(data.get("title") or "").strip()
    subtitle = str(data.get("subtitle") or "").strip()
    headers = [str(h).strip() for h in (data.get("headers") or [])]
    rows = [
        [str(c).strip() for c in r]
        for r in (data.get("rows") or [])
        if isinstance(r, list)
    ]
    footer = str(data.get("footer") or "").strip()
    ncol = max([len(headers)] + [len(r) for r in rows]) if (headers or rows) else 0
    if ncol == 0:
        raise ValueError("empty table")

    def _font(path, size):
        # BASIC layout so our own reshaping/bidi is respected (Raqm would reverse it again)
        try:
            try:
                return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.BASIC)
            except Exception:
                return ImageFont.truetype(path, size)
        except Exception:
            return ImageFont.load_default()

    f_title = _font(bot.PDF_BOLD_PATH, 74)
    f_sub = _font(bot.PDF_FONT_PATH, 44)
    f_head = _font(bot.PDF_BOLD_PATH, 40)
    f_cell = _font(bot.PDF_FONT_PATH, 38)
    f_foot = _font(bot.PDF_FONT_PATH, 34)

    W = 1080
    margin = 60
    head_h = 96
    row_h = 96
    top = margin + (110 if title else 30) + (70 if subtitle else 20) + 30
    table_h = (head_h if headers else 0) + row_h * len(rows)
    H = top + table_h + (130 if footer else 80) + margin

    img = Image.new("RGB", (W, H), (247, 245, 236))
    d = ImageDraw.Draw(img)
    d.rectangle([22, 22, W - 22, H - 22], outline=(58, 110, 89), width=3)

    y = margin
    if title:
        d.text((W // 2, y + 50), _ar_shape(title), font=f_title, fill=(46, 94, 78), anchor="mm")
        y += 110
    if subtitle:
        d.text((W // 2, y + 30), _ar_shape(subtitle), font=f_sub, fill=(176, 138, 90), anchor="mm")
        y += 70
    y += 30

    table_w = W - 2 * margin
    col_w = table_w / ncol

    def col_x(cidx):
        return margin + table_w - (cidx + 1) * col_w

    def draw_row(vals, yy, hh, is_head, fill):
        if fill is not None:
            d.rectangle([margin, yy, margin + table_w, yy + hh], fill=fill)
        d.rectangle([margin, yy, margin + table_w, yy + hh], outline=(84, 138, 116), width=2)
        for cidx in range(ncol):
            v = vals[cidx] if cidx < len(vals) else ""
            x = col_x(cidx)
            d.line([x, yy, x, yy + hh], fill=(84, 138, 116), width=2)
            d.text(
                (x + col_w / 2, yy + hh / 2),
                _ar_shape(v),
                font=f_head if is_head else f_cell,
                fill=(255, 255, 255) if is_head else (34, 48, 42),
                anchor="mm",
            )

    yy = y
    if headers:
        draw_row(headers, yy, head_h, True, (111, 159, 139))
        yy += head_h
    for i, r in enumerate(rows):
        draw_row(r, yy, row_h, False, (255, 255, 255) if i % 2 == 0 else (232, 241, 236))
        yy += row_h

    if footer:
        d.text((W // 2, yy + 70), _ar_shape(footer), font=f_foot, fill=(46, 94, 78), anchor="mm")

    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


async def send_table_image(msg, data: dict, caption: str = "") -> None:
    import bot

    await bot._ensure_pdf_font()
    await bot._ensure_pdf_bold()
    png = render_table_png(data)
    await msg.reply_photo(photo=io.BytesIO(png), caption=(caption or "✅ جدول جاهز")[:900])


async def table_from_image(msg, b64: str) -> bool:
    import bot

    try:
        parts = [
            {"inlineData": {"mimeType": "image/jpeg", "data": b64}},
            {"text": TABLE_VISION_PROMPT},
        ]
        raw = await bot.gemini_generate(
            [{"role": "user", "parts": parts}], max_tokens=2048, chat_id=msg.chat_id
        )
        data = _extract_json(raw)
        if not data or not (data.get("headers") or data.get("rows")):
            return False
        await send_table_image(msg, data)
        return True
    except Exception as e:
        log.warning("table from image failed: %s", e)
        return False


async def table_from_photo(update, context, msg) -> bool:
    try:
        tg_photo = msg.photo[-1]
        tg_file = await context.bot.get_file(tg_photo.file_id)
        raw_bytes = bytes(await tg_file.download_as_bytearray())
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        await bot_typing(context, msg.chat_id)
        return await table_from_image(msg, b64)
    except Exception as e:
        log.warning("table photo branch failed: %s", e)
        return False


async def bot_typing(context, chat_id) -> None:
    import bot

    await bot.typing(context, chat_id)


async def cmd_table(update, context) -> None:
    import bot

    if not bot.allowed(update):
        return await bot.deny(update)
    bot.touch_user(update)
    if bot.over_daily_limit(update):
        await update.message.reply_text("وصلت للحد اليومي، جرب باچر.")
        return
    msg = update.message
    text = " ".join(context.args).strip()
    if not text and msg.reply_to_message and msg.reply_to_message.text:
        text = msg.reply_to_message.text
    if not text:
        await msg.reply_text(
            "اكتب: /table العنوان والأعمدة والصفوف — مثال: /table جدول الامتحانات، الأعمدة: التاريخ المادة، الصفوف: 26/12 فسلجة، 28/12 عربي"
        )
        return
    await bot.typing(context, msg.chat_id)
    try:
        raw = await bot.gemini_generate(
            [
                {
                    "role": "user",
                    "parts": [{"text": TABLE_TEXT_PROMPT + text[: bot.MAX_TEXT_CHARS]}],
                }
            ],
            max_tokens=2048,
            chat_id=msg.chat_id,
        )
        data = _extract_json(raw)
        if not data:
            await msg.reply_text("ما كدرت أفهم الجدول، وضّح الأعمدة والصفوف أكثر.")
            return
        await send_table_image(msg, data)
    except Exception as e:
        bot.record_error("table", str(e))
        await msg.reply_text(f"ما كدرت أسوي الجدول: {e}")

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

    from PIL import Image, ImageDraw, ImageFont, features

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

    # raqm shapes Arabic itself and keeps the harakat in place
    raqm = features.check("raqm")
    engine = ImageFont.Layout.RAQM if raqm else ImageFont.Layout.BASIC
    extra = {"direction": "rtl", "language": "ar"} if raqm else {}

    def shape(s):
        return s if raqm else _ar_shape(s)

    def _font(path, size):
        try:
            try:
                return ImageFont.truetype(path, size, layout_engine=engine)
            except Exception:
                return ImageFont.truetype(path, size)
        except Exception:
            return ImageFont.load_default()

    f_title = _font(bot.PDF_BOLD_PATH, 84)
    f_sub = _font(bot.PDF_FONT_PATH, 48)
    f_head = _font(bot.PDF_BOLD_PATH, 42)
    f_cell = _font(bot.PDF_FONT_PATH, 42)
    f_foot = _font(bot.PDF_FONT_PATH, 40)

    W = 1080
    margin = 70
    head_h = 108
    row_h = 102
    line_h = 58
    gap = 14
    table_w = W - 2 * margin

    weights = []
    for cidx in range(ncol):
        vals = []
        if cidx < len(headers):
            vals.append(headers[cidx])
        for r in rows:
            if cidx < len(r):
                vals.append(r[cidx])
        longest = max([len(v) for v in vals] or [4])
        weights.append(max(3, min(14, longest)))

    total_w = sum(weights)
    col_ws = [table_w * w / total_w for w in weights]
    measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    def width(s, font):
        return measure.textlength(shape(s), font=font, **extra)

    def fit(s, font, limit=W - 100):
        size = font.size
        while size > 24 and width(s, font) > limit:
            size -= 2
            font = font.font_variant(size=size)
        return font

    def wrap(s, font, limit):
        lines, cur = [], ""
        for word in s.split():
            trial = f"{cur} {word}".strip()
            if cur and width(trial, font) > limit:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        return lines + [cur] if cur else lines or [""]

    def layout(vals, font, min_h):
        cells = [
            wrap(vals[i] if i < len(vals) else "", font, col_ws[i] - 24) for i in range(ncol)
        ]
        return cells, max(min_h, max(len(c) for c in cells) * line_h + 40)

    head_cells, head_h = layout(headers, f_head, head_h) if headers else ([], 0)
    laid = [layout(r, f_cell, row_h) for r in rows]

    top = margin + 40 + (120 if title else 20) + (76 if subtitle else 16) + 40
    table_h = (head_h + gap if headers else 0) + sum(h + gap for _, h in laid) - gap
    H = top + max(table_h, 0) + (150 if footer else 70) + margin

    bg = (250, 248, 240)
    sage = (109, 150, 130)
    sage_dark = (48, 92, 74)
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)

    c = (196, 168, 128)
    L = 85
    o = 26
    for (x0, y0, dx, dy) in (
        (o, o, 1, 1),
        (W - o, o, -1, 1),
        (o, H - o, 1, -1),
        (W - o, H - o, -1, -1),
    ):
        d.line([(x0, y0), (x0 + dx * L, y0)], fill=c, width=3)
        d.line([(x0, y0), (x0, y0 + dy * L)], fill=c, width=3)

    y = margin + 40
    if title:
        d.text((W // 2, y + 58), shape(title), font=fit(title, f_title), fill=sage_dark, anchor="mm", **extra)
        y += 120
    if subtitle:
        d.text((W // 2, y + 36), shape(subtitle), font=fit(subtitle, f_sub), fill=(170, 132, 84), anchor="mm", **extra)
        y += 76
    y += 40

    table_w = W - 2 * margin

    col_right = []
    acc = margin + table_w
    for cidx in range(ncol):
        col_right.append(acc)
        acc -= col_ws[cidx]

    def col_bounds(cidx):
        return col_right[cidx] - col_ws[cidx], col_right[cidx]

    def draw_strip(vals, yy, hh, is_head, fill):
        d.rounded_rectangle(
            [margin, yy, margin + table_w, yy + hh],
            radius=22,
            fill=fill,
            outline=(140, 172, 155) if not is_head else fill,
            width=2,
        )
        font = f_head if is_head else f_cell
        for cidx in range(ncol):
            lines = vals[cidx]
            x0, x1 = col_bounds(cidx)
            first = yy + hh / 2 - (len(lines) - 1) * line_h / 2
            for n, line in enumerate(lines):
                d.text(
                    ((x0 + x1) / 2, first + n * line_h),
                    shape(line),
                    font=fit(line, font, col_ws[cidx] - 16),
                    fill=(255, 255, 255) if is_head else (30, 44, 38),
                    anchor="mm",
                    **extra,
                )

    yy = y
    if headers:
        draw_strip(head_cells, yy, head_h, True, sage)
        yy += head_h + gap
    for i, (cells, hh) in enumerate(laid):
        draw_strip(cells, yy, hh, False, (255, 255, 255) if i % 2 == 0 else (228, 240, 233))
        yy += hh + gap

    if footer:
        fy = yy + 55
        foot_font = fit(footer, f_foot, W - 220)
        fw = width(footer, foot_font)
        d.text((W // 2, fy), shape(footer), font=foot_font, fill=sage_dark, anchor="mm", **extra)
        for sx in (-1, 1):
            ex = W // 2 + sx * (fw / 2 + 34)
            d.ellipse([ex - 7, fy - 7, ex + 7, fy + 7], fill=(170, 132, 84))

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

"""Arabic text-card images (Quran verses, duas, poems) drawn in code with Amiri."""
from __future__ import annotations

import io
import json
import logging
import re

log = logging.getLogger("ai-adm")

TEXT_CARD_PROMPT = (
    "الطلب التالي يريد صورة فيها كتابة نص عربي: سورة، آية، دعاء، حديث، شعر، حكمة، "
    "أو ملخص أو خلاصة أو نقاط أو عبارة أو معلومة يريدها مكتوبة بالصورة. "
    "أعد JSON فقط بهذا الشكل بلا أي شرح:\n"
    '{"title":"عنوان قصير","lines":["سطر","سطر"],"source":"سطر صغير مثل اسم السورة أو قائلها أو فارغ","footer":"سطر ختامي قصير أو فارغ"}\n'
    "القواعد: title عنوان قصير أقل من 40 حرفاً؛ lines النص كاملاً مقسماً أسطراً قصيرة 25-35 حرفاً للسطر وبلا أرقام آيات؛ "
    "وإذا كان الطلب ملخصاً أو نقاطاً اجعل كل نقطة سطراً يبدأ بعلامة • وعدد الأسطر 5-9 كحد أقصى؛ "
    "وإذا كان آية أو دعاء فحافظ على النص والتشكيل كما هو؛ source سطر صغير أو فارغ؛ footer سطر ختامي قصير أو فارغ. "
    "إذا كان الطلب بالإنجليزية فاكتب title و lines بالإنجليزية. إذا الطلب مو طلب كتابة نص أعد {} فقط.\n\n"
)

# whole words only: "بيت" (house) and "نص" (half) must not count
CARD_RE = re.compile(
    r"(?<![\u0621-\u064A])[وب]?(?:ال)?"
    r"(?:سورة|قرآن|القرآن|آية|اية|آيات|ايات|دعاء|أدعية|ادعية|أذكار|اذكار|قصيدة|"
    r"أبيات|ابيات|بيت شعر|حكمة|مخطوطة|خط عربي|نص مكتوب|كلام مكتوب|حديث شريف|حديث نبوي|"
    r"ملخص|خلاصة|تلخيص|مقولة|عبارة|عبارات|جملة|بطاقة نصية|نقاط|كلام)"
    r"(?![\u0621-\u064A])"
    r"|^\s*(?:حديث|شعر|ملخص)(?![\u0621-\u064A])"
    r"|(?i:\b(?:summary|cram notes|study card|notes card|quote card|flashcard)\b)"
)


def looks_like_text_card(text: str) -> bool:
    return bool(CARD_RE.search(text or ""))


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


def _ar_shape(s: str) -> str:
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display

        return get_display(arabic_reshaper.reshape(s or ""), base_dir="R")
    except Exception:
        return s or ""


def render_text_png(data: dict) -> bytes:
    import bot

    from PIL import Image, ImageDraw, ImageFont, features

    title = str(data.get("title") or "").strip()
    lines = [str(x).strip() for x in (data.get("lines") or []) if str(x).strip()]
    source = str(data.get("source") or "").strip()
    footer = str(data.get("footer") or "").strip()
    if not lines:
        raise ValueError("empty text")
    theme = str(data.get("theme") or "light").strip().lower()

    # raqm shapes Arabic itself and keeps the harakat in place
    raqm = features.check("raqm")
    engine = ImageFont.Layout.RAQM if raqm else ImageFont.Layout.BASIC

    def _font(path, size):
        try:
            try:
                return ImageFont.truetype(path, size, layout_engine=engine)
            except Exception:
                return ImageFont.truetype(path, size)
        except Exception:
            return ImageFont.load_default()

    def put(y_mid, s, font, color):
        extra = {"direction": "rtl", "language": "ar"} if (raqm and is_ar) else {}
        shaped = s if (raqm or not is_ar) else _ar_shape(s)
        size = font.size
        # shrink a long line until it fits inside the frame
        while size > 24 and d.textlength(shaped, font=font, **extra) > W - 150:
            size -= 2
            font = font.font_variant(size=size)
        d.text((W // 2, y_mid), shaped, font=font, fill=color, anchor="mm", **extra)

    all_text = title + "".join(lines) + source + footer
    is_ar = any("\u0600" <= ch <= "\u06FF" for ch in all_text)
    lat_b = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    lat_r = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    if is_ar:
        f_title = _font(bot.PDF_BOLD_PATH, 72)
        f_line = _font(bot.PDF_FONT_PATH, 50)
        f_small = _font(bot.PDF_FONT_PATH, 38)
    else:
        f_title = _font(lat_b, 62)
        f_line = _font(lat_r, 44)
        f_small = _font(lat_r, 34)

    W = 1080
    line_h = 84
    head = 150 if title else 60
    body_h = len(lines) * line_h
    tail = (70 if source else 0) + (90 if footer else 0)
    H = head + body_h + tail + 190

    if theme == "dark":
        paper = (18, 26, 38)
        ink = (232, 232, 222)
        gold = (214, 176, 108)
        green = (140, 208, 176)
        inner = (60, 78, 96)
    elif theme == "gold":
        paper = (28, 22, 14)
        ink = (255, 232, 176)
        gold = (222, 176, 92)
        green = (255, 214, 130)
        inner = (110, 86, 48)
    else:
        paper = (250, 246, 234)
        ink = (34, 52, 44)
        gold = (176, 140, 88)
        green = (44, 88, 70)
        inner = (200, 172, 128)
    img = Image.new("RGB", (W, H), paper)
    d = ImageDraw.Draw(img)
    d.rectangle([30, 30, W - 30, H - 30], outline=gold, width=4)
    d.rectangle([48, 48, W - 48, H - 48], outline=inner, width=2)

    y = 80
    if title:
        put(y + 44, title, f_title, green)
        y += 108
        d.line([(W // 2 - 150, y), (W // 2 + 150, y)], fill=gold, width=3)
        d.ellipse([W // 2 - 9, y - 9, W // 2 + 9, y + 9], fill=gold)
        y += 42

    for ln in lines:
        put(y + line_h // 3, ln, f_line, ink)
        y += line_h

    if source:
        y += 18
        put(y + 24, source, f_small, gold)
        y += 54
    if footer:
        y += 20
        put(y + 24, footer, f_small, green)

    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


async def text_card_from_request(msg, prompt: str) -> bool:
    import bot

    try:
        raw = await bot.gemini_generate(
            [{"role": "user", "parts": [{"text": TEXT_CARD_PROMPT + prompt[:1500]}]}],
            max_tokens=2048,
            chat_id=msg.chat_id,
        )
        data = _extract_json(raw)
        if not data or not data.get("lines"):
            return False
        low = prompt.lower()
        if any(w in low for w in ("داكن", "غامق", "ليلي", "اسود", "أسود", "dark")):
            data["theme"] = "dark"
        elif any(w in low for w in ("ذهبي", "gold")):
            data["theme"] = "gold"
        else:
            data["theme"] = "light"
        await bot._ensure_pdf_font()
        await bot._ensure_pdf_bold()
        png = render_text_png(data)
        title = str(data.get("title") or "").strip()
        await msg.reply_photo(photo=io.BytesIO(png), caption=(title or "نص")[:200])
        return True
    except Exception as e:
        log.warning("text card failed: %s", e)
        return False

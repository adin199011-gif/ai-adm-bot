"""Voice summary (/voice, /listen) — Arabic/English TTS through Gemini."""
import base64
import io
import logging
import os
import wave

import httpx
from telegram.ext import CommandHandler

log = logging.getLogger("ai-adm")
BOT = None

TTS_MODEL = "gemini-2.5-flash-preview-tts"
TTS_VOICE_AR = "Kore"
TTS_VOICE_EN = "Puck"

SUM_PROMPT = (
    "لخّص المحتوى التالي للدراسة بصوت مسموع في 6 إلى 10 جمل قصيرة وواضحة، "
    "بلا رموز ولا عناوين ولا نقاط، وباللغة العربية إذا المحتوى عربي وبالإنجليزي إن كان إنجليزي.\n\n"
)


def _wav(pcm: bytes, rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


async def _tts(text: str, is_ar: bool) -> bytes:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{TTS_MODEL}:generateContent"
    body = {
        "contents": [{"parts": [{"text": text[:4000]}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": TTS_VOICE_AR if is_ar else TTS_VOICE_EN}
                }
            },
        },
    }
    async with httpx.AsyncClient(timeout=120) as c:
        r = await c.post(
            url,
            headers={"x-goog-api-key": BOT.GEMINI_API_KEY, "Content-Type": "application/json"},
            json=body,
        )
    if r.status_code != 200:
        raise RuntimeError(f"TTS {r.status_code}: {r.text[:160]}")
    data = r.json()
    parts = data["candidates"][0]["content"]["parts"]
    for p in parts:
        inline = p.get("inlineData") or p.get("inline_data")
        if inline and inline.get("data"):
            raw = base64.b64decode(inline["data"])
            mime = inline.get("mimeType") or inline.get("mime_type") or ""
            rate = 24000
            if "rate=" in mime:
                try:
                    rate = int(mime.split("rate=")[1].split(";")[0])
                except Exception:
                    pass
            return _wav(raw, rate)
    raise RuntimeError("ما وصل صوت")


async def cmd_voice(update, context) -> None:
    if not BOT.allowed(update):
        return await BOT.deny(update)
    BOT.touch_user(update)
    msg = update.message
    topic = " ".join(context.args or []).strip()
    if not topic and msg.reply_to_message:
        topic = (msg.reply_to_message.text or msg.reply_to_message.caption or "").strip()
    if not topic:
        await msg.reply_text("🎧 اكتب الموضوع بعد الأمر أو رُد على شرح، مثال:\n/voice الخلية وأنواعها")
        return
    await BOT.typing(context, msg.chat_id)
    is_ar = bool(BOT.ARABIC_RE.search(topic))
    try:
        if len(topic) > 120:
            pr = (SUM_PROMPT if is_ar else "Summarize for listening in 6-10 short sentences, no symbols:\n\n") + topic[:14000]
        else:
            pr = (SUM_PROMPT if is_ar else "Write a short 6-10 sentence spoken summary of this topic in English, no symbols:\n\n") + topic[:2000]
        summary = await BOT.gemini_generate(
            [{"role": "user", "parts": [{"text": pr}]}],
            max_tokens=1200,
            chat_id=msg.chat_id,
        )
        audio = await _tts(summary, is_ar)
    except Exception as e:
        BOT.record_error("voice", str(e))
        await msg.reply_text(f"ما كدرت أسوي الملخص الصوتي: {e}")
        return
    try:
        wav_path = f"/tmp/vs_{msg.chat_id}.wav"
        with open(wav_path, "wb") as f:
            f.write(audio)
        with open(wav_path, "rb") as f:
            await msg.reply_audio(f, caption="🎧 ملخص صوتي", title="AI ADM")
        os.remove(wav_path)
    except Exception as e:
        BOT.record_error("voice-send", str(e))
        await msg.reply_text(f"ما كدرت أرسل الصوت: {e}")


def register(app, bot_module):
    global BOT
    BOT = bot_module
    app.add_handler(CommandHandler("voice", cmd_voice))
    app.add_handler(CommandHandler("listen", cmd_voice))

"""One-time apply: studio patch 2 (robust parse_quiz + strict quiz in smart_buttons)."""
import sys

t = open("bot.py", encoding="utf-8").read()

NEW_PARSE = r'''_ORD_WORDS = "الأول|الاول|الثاني|الثالث|الرابع|الخامس|السادس|السابع|الثامن|التاسع|العاشر"


def parse_quiz(text: str) -> list[dict]:
    s = (text or "").replace("**", "")
    s = re.sub(rf"(?<!^)\s+(?=[\(\[]?(?:[{_AR_OPT}]|[A-D])[\)\]]\s+\S)", "\n", s)
    s = re.sub(
        r"(?<!^)\s+(?=(?:الإجابة|الاجابة|الجواب|الحل|Answer|Correct)"
        r"(?:\s+(?:الصحيحة|الصحيح|هو|هي|answer|is))*\s*[:：\-])",
        "\n",
        s,
        flags=re.I,
    )
    qs: list[dict] = []
    cur = None
    for raw in s.splitlines():
        line = raw.strip()
        if not line:
            continue
        ma = re.match(
            rf"^(?:الإجابة|الاجابة|الجواب|الحل|Answer|Correct)"
            rf"(?:\s+(?:الصحيحة|الصحيح|هو|هي|answer|is))*"
            rf"\s*[:：\-]?\s*[\(\[]?([{_AR_OPT}A-D])(?![\w\u0621-\u064A])",
            line,
            re.I,
        )
        if ma and cur is not None:
            raw_ch = ma.group(1)
            key = raw_ch.upper() if raw_ch.isascii() else raw_ch
            cur["ans"] = LETTERS.get(key)
            continue
        mo = re.match(rf"^[\(\[]?([{_AR_OPT}A-D])[\)\]\.\-]\s*(.+)$", line, re.I)
        if mo and cur is not None and len(cur["opts"]) < 4:
            raw_ch = mo.group(1)
            ch = raw_ch.upper() if raw_ch.isascii() else raw_ch
            cur["opts"].append((ch, mo.group(2).strip()))
            continue
        mq = re.match(
            r"^(?:(?:السؤال|سؤال|س|Question|Q)\s*)?([0-9٠-٩]+)\s*[\.\)\-:]\s*(.*)$",
            line,
            re.I,
        )
        if not mq:
            mq = re.match(rf"^(?:السؤال|سؤال)\s+(?:{_ORD_WORDS})\s*[:：\-]?\s*(.*)$", line)
        if mq:
            qtxt = (mq.group(mq.lastindex or 1) or "").strip()
            cur = {"q": qtxt, "opts": [], "ans": None}
            qs.append(cur)
            continue
        if cur is not None and not cur["opts"] and cur["ans"] is None:
            cur["q"] = (cur["q"] + " " + line).strip()
    good = []
    for q in qs:
        if q["q"] and len(q["opts"]) >= 2 and q["ans"] is not None and q["ans"] < len(q["opts"]):
            good.append(q)
    return good
'''

i = t.find("def parse_quiz(text: str) -> list[dict]:")
j = t.find("\n\n\ndef ", i)
if i < 0 or j < 0:
    print("parse_quiz NOT FOUND")
    sys.exit(1)
if "_ORD_WORDS" in t[:i]:
    i = t.find("_ORD_WORDS = ")
    j2 = t.find("\n\n\ndef ", i)
    t = t[:i] + NEW_PARSE + t[j2 + 3:]
else:
    t = t[:i] + NEW_PARSE + t[j + 3:]
compile(t, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(t)

sb = open("smart_buttons.py", encoding="utf-8").read()

NEW_SB = r'''    # action == "quiz": interactive MCQ quiz from the bot's last reply
    quiz_sys = (
        "أنت مولّد اختبارات صارم. أخرج أسئلة الاختيار من متعدد المرقمة فقط بالشكل المطلوب، "
        "دون أي تحية أو عبارة مثل «حسناً لنبدأ» أو سؤال القارئ «ما هي الإجابة برأيك»."
    )
    base_q = BOT.QUIZ_PROMPT + excerpt
    if not is_ar:
        base_q = (
            "Write 8 to 10 MCQs in English (each option A/B/C/D and 'Answer: B' "
            "on its own separate line, no intro or conversational text):\n\n" + base_q
        )

    qs: list[dict] = []
    raw = ""
    for attempt in range(2):
        extra = "" if attempt == 0 else "التزم حرفياً بوضع الرقم 1. وكل خيار وسطر الإجابة في سطر مستقل:\n"
        try:
            raw = await BOT.gemini_generate(
                [{"role": "user", "parts": [{"text": extra + base_q}]}],
                system=quiz_sys,
                max_tokens=3072,
                chat_id=chat_id,
            )
        except Exception as e:
            BOT.record_error("sb-quiz", str(e))
            await msg.reply_text(f"ما كدرت أعمل الأسئلة: {e}")
            return
        qs = BOT.parse_quiz(raw)
        log.info("sb:quiz attempt=%d raw_len=%d parsed=%d", attempt + 1, len(raw or ""), len(qs))
        if len(qs) >= 2:
            break

    BOT.add_history(chat_id, "user", "📝 اختبرني بيه" if is_ar else "📝 Quiz me")
    BOT.add_history(chat_id, "model", raw[:2000])
    if len(qs) < 2:
        BOT.record_error("sb-quiz-parse", (raw or "")[:400])
        await msg.reply_text(
            "ما كدرت أرتّب أسئلة الأزرار من هذا الرد، جرّب مرة ثانية."
            if is_ar
            else "Could not format the quiz buttons for this reply, please try again."
        )
        return

    BOT.QUIZ_STATE[chat_id] = {
        "qs": qs,
        "i": 0,
        "score": 0,
        "topic": (excerpt.splitlines()[0][:60] if excerpt.splitlines() else "") or "مراجعة",
    }
    BOT.bump_usage(update.effective_user.id, "quiz")
    intro = (
        f"🎯 اختبار {len(qs)} أسئلة من الشرح السابق:"
        if is_ar
        else f"🎯 {len(qs)}-question quiz from the explanation:"
    )
    await msg.reply_text(intro)
    try:
        await BOT.send_quiz_question(context, chat_id, BOT.QUIZ_STATE[chat_id])
    except Exception as e:
        log.exception("sb:quiz send_quiz_question failed")
        BOT.record_error("sb-quiz-send", str(e))
        BOT.QUIZ_STATE.pop(chat_id, None)
        await msg.reply_text(f"ما كدرت أرسل أزرار الاختبار: {e}")
'''

i = sb.find('    # action == "quiz"')
j = sb.find("\n\ndef register(", i)
if i < 0 or j < 0:
    print("smart_buttons quiz NOT FOUND")
    sys.exit(1)
sb = sb[:i] + NEW_SB + sb[j:]
compile(sb, "smart_buttons.py", "exec")
open("smart_buttons.py", "w", encoding="utf-8").write(sb)
print("applied ok")

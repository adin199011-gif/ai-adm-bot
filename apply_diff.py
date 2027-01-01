"""One-time apply: quiz fixes (8-10 Qs, strict format, flexible parse_quiz, retry, buttons)."""
import sys

text = open("bot.py", encoding="utf-8").read()

NEW_PROMPT = '''QUIZ_PROMPT = (
    "اعمل اختباراً من 8 إلى 10 أسئلة اختيار من متعدد عن الموضوع التالي، بلغة المستخدم، "
    "واتبع هذا الشكل بالضبط بدون أي نص أو مقدمة أو شرح:\n"
    "1. نص السؤال الأول\n"
    "أ) الخيار الأول\n"
    "ب) الخيار الثاني\n"
    "ج) الخيار الثالث\n"
    "د) الخيار الرابع\n"
    "الإجابة: ب\n\n"
    "2. نص السؤال الثاني\n"
    "أ) ...\n"
    "الإجابة: أ\n\n"
    "شروط إلزامية:\n"
    "- اكتب 8 إلى 10 أسئلة.\n"
    "- كل سؤال في سطر، وكل خيار (أ/ب/ج/د أو A/B/C/D) في سطر مستقل تماماً، وسطر الإجابة في سطر مستقل بعد الخيار الرابع مباشرة.\n"
    "- لا تضع خيارين في سطر واحد، ولا تكتب ** أو *.\n"
    "- قواعد الدقة: لا تخترع أرقاماً أو مصادر أو أسماء أدوية أو جرعات، وإذا ما أنت متأكد من معلومة فلا تسأل عنها.\n"
    "الموضوع:\n\n"
)'''

if "8 إلى 10 أسئلة" not in text:
    s = text.find("QUIZ_PROMPT = (")
    e = text.find("\n)\n", s)
    if s < 0 or e < 0:
        print("QUIZ_PROMPT NOT FOUND")
        sys.exit(1)
    text = text[:s] + NEW_PROMPT + text[e + 3:]

NEW_PARSE = '''def parse_quiz(text: str) -> list[dict]:
    s = (text or "").replace("**", "")
    s = re.sub(rf"(?<!^)\\s+(?=[\\(\\[]?(?:[{_AR_OPT}]|[A-D])[\\)\\]]\\s+\\S)", "\\n", s)
    s = re.sub(
        r"(?<!^)\\s+(?=(?:الإجابة|الجواب|الحل|Answer|Correct)"
        r"(?:\\s+(?:الصحيحة|الصحيح|answer))?\\s*[:：])",
        "\\n",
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
            rf"^(?:الإجابة|الجواب|الحل|Answer|Correct)(?:\\s+(?:الصحيحة|الصحيح|answer))?"
            rf"\\s*[:：]?\\s*[\\(\\[]?([{_AR_OPT}A-D])(?![\\w])",
            line,
            re.I,
        )
        if ma and cur is not None:
            raw_ch = ma.group(1)
            key = raw_ch.upper() if raw_ch.isascii() else raw_ch
            cur["ans"] = LETTERS.get(key)
            continue
        mo = re.match(rf"^[\\(\\[]?([{_AR_OPT}A-D])[\\)\\]\\.\\-]\\s*(.+)$", line, re.I)
        if mo and cur is not None and len(cur["opts"]) < 4:
            raw_ch = mo.group(1)
            ch = raw_ch.upper() if raw_ch.isascii() else raw_ch
            cur["opts"].append((ch, mo.group(2).strip()))
            continue
        mq = re.match(r"^(\\d+)\\s*[\\.\\)]\\s*(.+)$", line)
        if mq:
            cur = {"q": mq.group(2).strip(), "opts": [], "ans": None}
            qs.append(cur)
    good = []
    for q in qs:
        if len(q["opts"]) >= 2 and q["ans"] is not None and q["ans"] < len(q["opts"]):
            good.append(q)
    return good
'''

if "(?<!^)" not in text:
    i = text.find("def parse_quiz(text: str) -> list[dict]:")
    j = text.find("\n\n\ndef ", i)
    if i < 0 or j < 0:
        print("parse_quiz NOT FOUND")
        sys.exit(1)
    text = text[:i] + NEW_PARSE + text[j + 3:]

compile(text, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(text)

sb = open("smart_buttons.py", encoding="utf-8").read()
if "base_q = BOT.QUIZ_PROMPT + excerpt" not in sb:
    i = sb.find('    # action == "quiz"')
    j = sb.find("\n\ndef register(", i)
    if i < 0 or j < 0:
        print("smart_buttons quiz NOT FOUND")
        sys.exit(1)
    NEW_SB = '''    # action == "quiz": interactive MCQ quiz from the bot's last reply
    qs: list[dict] = []
    raw = ""
    base_q = BOT.QUIZ_PROMPT + excerpt
    if not is_ar:
        base_q = (
            "Write 8 to 10 MCQs and options in English (each option A/B/C/D and "
            "'Answer: B' on its own separate line) following this exact format:\\n\\n" + base_q
        )
    for attempt in range(2):
        extra = "" if attempt == 0 else "\\u0627\\u0644\\u062a\\u0632\\u0645 \\u0628\\u0648\\u0636\\u0639 \\u0643\\u0644 \\u062e\\u064a\\u0627\\u0631 \\u0648\\u0633\\u0637\\u0631 \\u0627\\u0644\\u0625\\u062c\\u0627\\u0628\\u0629 \\u0641\\u064a \\u0633\\u0637\\u0631 \\u0645\\u0633\\u062a\\u0642\\u0644 \\u062a\\u0645\\u0627\\u0645\\u0627\\u064b:\\n"
        try:
            raw = await BOT.gemini_generate(
                [{"role": "user", "parts": [{"text": extra + base_q}]}],
                max_tokens=3072,
                chat_id=chat_id,
            )
        except Exception as e:
            BOT.record_error("sb-quiz", str(e))
            await msg.reply_text(f"\\u0645\\u0627 \\u0643\\u062f\\u0631\\u062a \\u0623\\u0639\\u0645\\u0644 \\u0627\\u0644\\u0623\\u0633\\u0626\\u0644\\u0629: {e}")
            return
        qs = BOT.parse_quiz(raw)
        if len(qs) >= 2:
            break
    BOT.add_history(chat_id, "user", "\\ud83d\\udcdd \\u0627\\u062e\\u062a\\u0628\\u0631\\u0646\\u064a \\u0628\\u064a\\u0647" if is_ar else "\\ud83d\\udcdd Quiz me")
    BOT.add_history(chat_id, "model", raw[:2000])
    if len(qs) < 2:
        await msg.reply_text(
            "\\u0645\\u0627 \\u0643\\u062f\\u0631\\u062a \\u0623\\u0631\\u062a\\u0651\\u0628 \\u0623\\u0633\\u0626\\u0644\\u0629 \\u0627\\u0644\\u0623\\u0632\\u0631\\u0627\\u0631 \\u0645\\u0646 \\u0647\\u0630\\u0627 \\u0627\\u0644\\u0631\\u062f\\u060c \\u062c\\u0631\\u0651\\u0628 \\u0645\\u0631\\u0629 \\u062b\\u0627\\u0646\\u064a\\u0629."
            if is_ar
            else "Could not format the quiz buttons for this reply, please try again."
        )
        return
    BOT.QUIZ_STATE[chat_id] = {
        "qs": qs,
        "i": 0,
        "score": 0,
        "topic": excerpt.splitlines()[0][:60] or "\\u0645\\u0631\\u0627\\u062c\\u0639\\u0629",
    }
    BOT.bump_usage(update.effective_user.id, "quiz")
    intro = (
        f"\\ud83c\\udfaf \\u0627\\u062e\\u062a\\u0628\\u0627\\u0631 {len(qs)} \\u0623\\u0633\\u0626\\u0644\\u0629 \\u0645\\u0646 \\u0627\\u0644\\u0634\\u0631\\u062d \\u0627\\u0644\\u0633\\u0627\\u0628\\u0642:"
        if is_ar
        else f"\\ud83c\\udfaf {len(qs)}-question quiz from the explanation:"
    )
    await msg.reply_text(intro)
    await BOT.send_quiz_question(context, chat_id, BOT.QUIZ_STATE[chat_id])
'''
    sb = sb[:i] + NEW_SB + sb[j:]
    compile(sb, "smart_buttons.py", "exec")
    open("smart_buttons.py", "w", encoding="utf-8").write(sb)

print("applied ok")

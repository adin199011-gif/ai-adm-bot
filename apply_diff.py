"""One-time apply: quiz fixes (small reliable string replacements)."""
import sys

t = open("bot.py", encoding="utf-8").read()
done = []

def rep(old, new, label):
    global t
    if new in t:
        done.append(label + ": already")
        return
    if old not in t:
        print("NOT FOUND:", label)
        sys.exit(1)
    t = t.replace(old, new, 1)
    done.append(label)

rep(
    "اعمل اختباراً قصيراً من 5 أسئلة",
    "اعمل اختباراً من 8 إلى 10 أسئلة",
    "prompt-count",
)
rep(
    "وهكذا خمسة أسئلة. لا تكتب أي شرح",
    "وهكذا 8 إلى 10 أسئلة. مهم جداً: ضع كل خيار (أ/ب/ج/د) في سطر مستقل، وسطر «الإجابة: أ» في سطر مستقل بعد خيارات كل سؤال، ولا تجمع الخيارات في فقرة. لا تكتب أي شرح",
    "prompt-format",
)
rep(
    "def parse_quiz(text: str) -> list[dict]:\n    qs: list[dict] = []\n    cur = None\n    for raw in (text or \"\").splitlines():",
    "def parse_quiz(text: str) -> list[dict]:\n    s = (text or \"\").replace(\"**\", \"\")\n    s = re.sub(r\"(?<!^)\\s+(?=[\\\\(\\\\[]?(?:[أ-يA-D])[\\\\)\\\\]]\\s+\\S)\", \"\\n\", s)\n    s = re.sub(r\"(?<!^)\\s+(?=(?:الإجابة|الجواب|Answer|Correct)\\s*[:：])\", \"\\n\", s, flags=re.I)\n    qs: list[dict] = []\n    cur = None\n    for raw in s.splitlines():",
    "parse-flex",
)

compile(t, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(t)

sb = open("smart_buttons.py", encoding="utf-8").read()

if 'Write 8 to 10 MCQs' not in sb:
    old = '"Write the 5 MCQs and options in English (A/B/C/D and \'Answer: B\') "'
    new = '"Write 8 to 10 MCQs and options in English (each option A/B/C/D and \'Answer: B\' on its own separate line) "'
    if old in sb:
        sb = sb.replace(old, new, 1)
        done.append("sb-count")
    else:
        print("SB COUNT NOT FOUND")

if 'ما كدرت أرتّب' not in sb:
    old = '    if len(qs) < 2:\n        await BOT._reply_chunks(msg, raw[:4000])\n        return'
    new = '    if len(qs) < 2:\n        await msg.reply_text("ما كدرت أرتّب أسئلة الأزرار من هذا الرد، جرّب مرة ثانية." if is_ar else "Could not format the quiz buttons for this reply, please try again.")\n        return'
    if old in sb:
        sb = sb.replace(old, new, 1)
        done.append("sb-fallback")
    else:
        print("SB FALLBACK NOT FOUND")

compile(sb, "smart_buttons.py", "exec")
open("smart_buttons.py", "w", encoding="utf-8").write(sb)
print("applied:", ", ".join(done))

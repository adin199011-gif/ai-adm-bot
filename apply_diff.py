"""One-time apply: stricter QUIZ_PROMPT format so quiz options become buttons."""
import sys

text = open("bot.py", encoding="utf-8").read()

if "كل خيار بسطر مستقل" in text:
    print("already applied")
    sys.exit(0)

OLD = '    "1. نص السؤال الأول\\n"'
NEW = (
    '    "مهم جداً: ضع كل خيار (أ/ب/ج/د) في سطر مستقل، وضع سطر الإجابة بسطر مستقل بعد خيارات كل سؤال، "\n'
    '    "ولا تجمع الخيارات في فقرة وحدة.\\n"\n'
    '    "1. نص السؤال الأول\\n"'
)
if OLD not in text:
    print("HUNK NOT FOUND")
    sys.exit(1)
text = text.replace(OLD, NEW, 1)
compile(text, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(text)
print("applied ok")

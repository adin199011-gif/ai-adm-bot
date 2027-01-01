"""One-time apply: wire photo_quiz."""
import sys

t = open("bot.py", encoding="utf-8").read()

if "import photo_quiz" not in t:
    old = "import iq_questions\n"
    if old not in t:
        print("IMPORT HUNK NOT FOUND")
        sys.exit(1)
    t = t.replace(old, "import iq_questions\nimport photo_quiz\n", 1)

if "photo_quiz.register(" not in t:
    old = "    iq_questions.register(app, sys.modules[__name__])\n"
    if old not in t:
        print("REGISTER HUNK NOT FOUND")
        sys.exit(1)
    t = t.replace(
        old,
        old + "    photo_quiz.register(app, sys.modules[__name__])\n",
        1,
    )

compile(t, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(t)
print("applied ok")

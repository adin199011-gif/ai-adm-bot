"""One-time apply: wire voice summary."""
import sys

t = open("bot.py", encoding="utf-8").read()

if "import voice_summary" not in t:
    old = "import photo_quiz\n"
    if old not in t:
        print("IMPORT HUNK NOT FOUND")
        sys.exit(1)
    t = t.replace(old, "import photo_quiz\nimport voice_summary\n", 1)

if "voice_summary.register(" not in t:
    old = "    photo_quiz.register(app, sys.modules[__name__])\n"
    if old not in t:
        print("REGISTER HUNK NOT FOUND")
        sys.exit(1)
    t = t.replace(old, old + "    voice_summary.register(app, sys.modules[__name__])\n", 1)

compile(t, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(t)
print("applied ok")

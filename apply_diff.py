"""One-time apply: wire /iq and /qtypes handlers."""
import sys

t = open("bot.py", encoding="utf-8").read()

if "import iq_questions" not in t:
    old = "import traps\n"
    if old not in t:
        print("IMPORT HUNK NOT FOUND")
        sys.exit(1)
    t = t.replace(old, "import traps\nimport iq_questions\n", 1)

if "iq_questions.register(" not in t:
    old = "    traps.register(app, sys.modules[__name__])\n"
    if old not in t:
        print("REGISTER HUNK NOT FOUND")
        sys.exit(1)
    t = t.replace(
        old,
        old + "    iq_questions.register(app, sys.modules[__name__])\n",
        1,
    )

compile(t, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(t)
print("applied ok")

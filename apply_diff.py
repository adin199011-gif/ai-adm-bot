"""One-time apply: wire /traps handler."""
import sys

t = open("bot.py", encoding="utf-8").read()

if "import traps" not in t:
    old = "import smart_buttons\n"
    if old not in t:
        print("IMPORT HUNK NOT FOUND")
        sys.exit(1)
    t = t.replace(old, "import smart_buttons\nimport traps\n", 1)

if "traps.register(" not in t:
    old = "    smart_buttons.register(app, sys.modules[__name__])\n"
    if old not in t:
        print("REGISTER HUNK NOT FOUND")
        sys.exit(1)
    t = t.replace(
        old,
        old + "    traps.register(app, sys.modules[__name__])\n",
        1,
    )

compile(t, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(t)
print("applied ok")

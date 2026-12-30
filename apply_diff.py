"""One-time apply: commands diff on bot.py, then commit via workflow."""
import re
import sys

DIFF = "commands_546067d.diff"


def apply_hunks(text, hunks):
    for h in hunks:
        old, new = [], []
        for l in h:
            if l.startswith("@@"):
                continue
            if l.startswith("-"):
                old.append(l[1:])
            elif l.startswith("+"):
                new.append(l[1:])
            elif l.startswith(" "):
                old.append(l[1:])
                new.append(l[1:])
        o = "".join(old)
        n = "".join(new)
        idx = text.find(o)
        if idx < 0:
            print("HUNK NOT FOUND:", o[:120])
            sys.exit(1)
        text = text[:idx] + n + text[idx + len(o):]
    return text


difftext = open(DIFF, encoding="utf-8").read()
parts = re.split(r"(?m)^@@.*?@@.*$", difftext)[1:]
text = open("bot.py", encoding="utf-8").read()
text = apply_hunks(text, [p.splitlines(keepends=True) for p in parts])
compile(text, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(text)
print("applied ok")

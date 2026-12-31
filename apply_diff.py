"""One-time apply: round 3 fixes (reminder math, tables without leading pipe, cover title, TOC numbers, docx keep-with-next, text-card guard, live heartbeat)."""
import base64
import gzip
import re
import sys

B64 = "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"
DIFF = gzip.decompress(base64.b64decode(B64)).decode("utf-8")

parts = re.split(r"(?m)^@@.*?@@.*$", DIFF)[1:]
text = open("bot.py", encoding="utf-8").read()
for p in parts:
    old, new = [], []
    for l in p.splitlines(keepends=True):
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
        print("HUNK NOT FOUND:", o[:60])
        sys.exit(1)
    text = text[:idx] + n + text[idx + len(o):]
compile(text, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(text)
print("applied ok")

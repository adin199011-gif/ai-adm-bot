"""One-time apply: strict mode, /compare, stream smoother (edit pacing, cursor, safe edits)."""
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

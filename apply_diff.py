"""One-time apply: /calc, /drug, /think."""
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

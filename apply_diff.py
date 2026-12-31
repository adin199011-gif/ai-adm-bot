"""One-time apply: draw requested Arabic text over generated images."""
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

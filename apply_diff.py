"""One-time apply: pharmacy section menu + calc dil arg check + strict toggle reload."""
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

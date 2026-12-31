"""One-time apply: richer file reading (pptx/xlsx/encodings + scanned PDF vision)."""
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
        print("HUNK NOT FOUND")
        sys.exit(1)
    text = text[:idx] + n + text[idx + len(o):]
compile(text, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(text)
print("applied ok")

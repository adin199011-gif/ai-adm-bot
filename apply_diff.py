"""One-time apply: gemini round 3 fixes (drug cache min_len, reply_chunks fallback, strict persistence/order, calc validation, pdf title/cells)."""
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

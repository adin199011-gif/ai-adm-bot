"""One-time apply: strict-from-file mode + /compare table image."""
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

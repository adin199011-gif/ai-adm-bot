"""One-time apply: define missing _extract_json (fixes /compare, /teach eval, /flashcards)."""
import base64
import gzip
import re
import sys

B64 = "H4sIAEGbNmsC/32QUUvDMBDH3/sp/hSElqzVDdxDUemLPvoFREbWXseVkozk1A3xu5u0HVSE5R4u+SX3S3JFUUDf7q2Ux3OilML+sqhrFJv15n61hRrzZo26TrAcgz2UX9oZNocspZYFneaB2go3Pl2B8r/HHcmHM3jRg6fkP1ExWuqwo5M43ciu99ZkElYVvLi8SlQs4g7GCkY+kYXq1RqaoOARYzGsQ5rmZVDwMctnSdiVsmPTZul3OsN+hG6iPxca7mM84C56+jDhq7e682Lb7qMyfqMcrG59Jm9c9VBYv89yOjV0FDyPia255p5BlMY3eTZetGkoC2SFlhvJQaGTUwlijO0c+JN2zUB62UwUTzFXyS/X5+c7AwIAAA=="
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

"""One-time apply: fix /teach eval prompt format."""
import base64
import gzip
import re
import sys

B64 = "H4sIACCSNWsC/51S226CQBB95ysm+wQBLPaihIQG05j0oU1NY/pCDFlxVVJdYHeMEuO/l5sXqr0OCbOzM3P27NkxTRPo1TjGVpIpuq7DeB94Hpg3Hds2uqDX3vMUUIDKjIcwYVMIkNFwHqQrJjGKuYpxEoUOSBQGhHOKQTRxIOKogXlf7DoKFCYYrgQHuqYRwowtIx4FM8aZoMhUxYTa/C0R8YIRB8hKMkEMIAkVKPONPIVsg/lq2O89PAaD15fnwbA1jcWSYkXDLf+a77TvLGu0yz9D0f8PLViyoCFTybbE3eUtFw7Y48OSbgKM3xmX7q1lnSRqWdza1xmtUrt72zHsXO3Ct9ul3IVVQmGWRHymhjEv+B0E1qoaFJlzPEXQNbg/CvxHJfpvvadPSjexSh6l9hJ9Uq7IyIC0DFMy8h07V8oA6lIuqyCX7/rC+/yamdrsKeyc7IW3OyGonUOcdKT76gP/7+tpUX+8XrO2edsGxMnAdBoD8/XQVIPzAUzzO9DBAwAA"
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

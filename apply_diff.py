"""One-time apply: text-card image requests before word-count and exam words block."""
import base64
import gzip
import re
import sys

B64 = "H4sIANaKNmsC/61UzW7TQBC+5ykGn2wlNukPAkVESiVS6AGK0koglcpy4nW7qrNr7DWQGxJpKT2A+gQccmgKgioqBSFufYrdt+AR2PUmTglBbdXuxbvr+b6Z75vR2rYN3s0mZU7UKRSLRWiODrUa2HPzM+XSbShm35ky1GoFUCthMY4i5EMVlh4u3K+7jxv1xaWnbqPuJGnTNIwSsBK0aEpYdcbSGByMYTeqwMAjfn5T0TFqxYilMYHVOEUFewj0SMfcAkwkKqAxZNtHy6uuTv5kuXFvxaoUiiq65cWqLIZeMRe3vQ3khJRuJW6It5Cb3aoIk1k6/ILkWbGEMjA1LM+k7qcRDG150FhYqa8Mc1n/qlz0wgTl/pxP9B+fVK9uledlj+5AUW7m1GbUrNHyXnqYAW5HMX2B3GiTMmqmke8xpFpFlDclyRo4Pm2lbUSYE+AQudi3/ubRicd3kq8dMel5K0Qe0aa7+tJUpNbYMl0C60SYbJh5znay4bQ2PZalymOlH+c2UbGDdOq8QF3NaETOZBgWNIbnGDeQGDdGz1OUMFOWWMrCJjkyVb7vbuKE0bhjntFSAiNNUGxo4Fpltlwur1uXgbepj0KJN9b4idjlA34IYoefgNiW+2OxK7bXjSmEkw2SOkNEhiY4SRRiZloW3IXZyrQJUTXEKAo7mYFmYZIeDH4g3vBPvC+6Yg/4N7EjdkGeB2KPHwHvy9/dvODh8bv8/oDfH9/3nxFjGmVPcQzEB8XwUxK/gzMU4jWcfuZfpOZ9mewtPzj9BfJnT7pxALyXebGnvDnmXxWgl8XuSKN0+ETG6QNtX2JK7UtMaT589jUMn3214bOve/jsCwzf6OFR70LCUh9TJ0HE16K1Ov0OOSgIUIth+Typ4h1VR+7eFVRfQfG2FNoV+/yIHyq5fwCYDMUXLwcAAA=="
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

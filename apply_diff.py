"""One-time apply: glyph sanitize fix."""
import base64
import gzip
import re
import sys

B64 = "H4sIAHRANmsC/3VSy27bMBC86ysWPIlWqFJybCMGWtgXt4cG8CWHIA4YyiJb1bJkUDQaIwjQb+mn5UvCpZTYykOEdjWzyyE1WMYYyC9ZbePdIYiiCLIXMJsBS0eT4dkEIp/TFGazAPAxyu5N5dJOFkZs6z9FJjcqFLla17kS2cGqJsyllTRurCl2IaUBuBWJ7z+vlz/E5XwJX8GV4q3bZ42smvAhiFCarPYpTziZAmHkrINJH6Z9OOzD8w4e9dL+juSC9+Gb6nuBiR6dtkz0+BSOZNKHEuHTv/8vxFq/EkH0SIMIV640rEslK/GrPOx+N6FV93aKplBg3zBP2wsg79zydagNEEJjb1kprfP81VHaazcqbvZZaMgNmsIz5pPGmEoPUoVxzH0ce2p8sdprxZWPrldrnd/iX7gXdT894opznixcYN3nfLH4YGM3N8h4E+BowlaaTV7/rcKyqNRHNiDvDu1ZhhxtR7IrY4rdXJZyrUIyGPg70CMjxFvmriValUK3Ct3UQlGBU8GOQaslWgHGGKHTds/JjxESPAPVH6erUQMAAA=="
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

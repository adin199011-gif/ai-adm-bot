"""One-time apply: prettier Arabic text overlay (gold gradient + glow + shadow)."""
import base64
import gzip
import re
import sys

B64 = "H4sIAGG9NmsC/5VV3W7aMBS+5ymO6I0zTEggMIaUCVXT2krVVu2mFxVChphgNYmjxPxk015hr7DbPd4eYcdOaBKGqs0XJra/8/mcz59Nv98HNlhJZadFp9frweo0mM+hP5yMptSdQM98jDyYzztwaoetiDjk4iuH9zBygCUBBLbiRxXxJFRbkm9ZygMKG5koX3cWAh/hDTj2dDKriXQzNH0fpu1pHQW++bF1t9yzTLBEEY33dWd1ei/gTMbwcHcPIk5lpuAuZiH/KCLFs06v5l0XyCiQ49ak4g2tTv+0VuZP6gndyCMMBjCkGGnR9lJVYnvypd7zeRFFPhmOxxSGnoed653zsWS9lZnfjePu+U4qk898eRCB2voxOxLMx4imU5tal9Hlju4U95pQGLVgDeFilj+jJkYvO+EH0r3vUiybwq1FwWkigxPuQ8YOtu6Ijm5BSg1bqsFfXqClHEaNRtUNotVKHnE3TW+HXOkhsUBmQBxMioJJr4ZfwYFlMcgdHjeEkTzUS3p0YtoYP5CGN+wbtstzdNV1tMuIltZ1am3fWpbVZlpGrMAtWnp9ubluKFadsYtn7HpOM17E4UvgWqJNc6E4qVmpRlCzjZ1KbdKIxauAwX5mLLs3lh2PW0ldQS43CgKWPWudg2bpesz/p3avYSuvtU1J/WrdWjh3ot12VrSdshwLLSmoOUFR3WJTkYMV0TLZV+qenNe955kSaxZBKKMAwowFgieqcVw482rCpZNaRxResLjmaUCUTI2kRx2vffnkLqAPXtO8Ur9bsUjIbQUZLaDXguQpSyoal5qAvmZuPmho9qJAASBjScgJrhqgNasxBoc0BIFlPAwMdRuSVW8eOlNnOkE9N1YbEp4goylCps4FyKqCuG8nCHl3CRIGdiQSTp60NoW++lps/FhUN56gydHiq3+4Fqh6dSHKN6bOY6dLXgppXxeK53efSWNR2y1ne04QRaH78Omm21hlByYUxHloZzyNimW6lUoS0/sYoF+aPYt2nGDma5YqIRN/0/3988cv+JbiH0yqnmZDx1l8R9I/C23/eD0HAAA="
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

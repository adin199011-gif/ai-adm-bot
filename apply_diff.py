"""One-time apply: DOCX per-line alignment and RTL."""
import base64
import gzip
import re
import sys

B64 = "H4sIAJdzNmsC/91W227jNhB991cQ2hepllnJ6yaI0Sxi5OIECJIgu2gLpIEgS5RDlKIUkt4kW/TfOyTliyzJ7qLpSwXYIkdznzNDDgYDFP84KxQu33r9fh/NlpuTEzQYHgahf4D65v1xiE5Oemj5pEWCpXpjRD44N4XIY+Y84qzgCkv6jaBjdKfccOhZAfKakFKhc/OiBR+v9ZSxlL2+XinxNrYr/WSiyLWRV1y85gxziWheFkKhZ26ZmjpXss8c7N8UnPT6lpiSDEVCsaiMRezqPw8NPhmWDTGaaUkqt+n6EUQtBF/T6s6aQO4EWNW6cVTiOVFRIaI4TSP44Hp1XrAEVJxRnrrP3HVexjOaUsfzOqxX+nFclgRE9DKP/yCEkZxwVVPhoz//8rbMZYVAYgGhcesfrGWLBWEigI84qjRvhiGaYRihTMvUgxEXgAPpeC3sEDlIdEdZU9mMcanZRNkhvc6TyFodxpIs9SVGlzMRFPC7j1l+O7Xsw9Em7w4grgG+gUMqo1i4iryqMZJKGCTOioJtyFm0GaorCLgQi+TJFc7D74vgIAgG+nVx8ej4SKtBUF7HZNu2FaOcSEghLxSRWJaMKkNyq26k8C2wy5cnyggQfkaMcNdweeOq94cjPwx08/8U+MNRrfk3HxXPGLGjAPQ613T+pNBU0BRNkgQqh0KnKbhjIDRz14ah4kWimKdILnI3tAAPNL7NB71N7DbQ3FXKkwAa7JMRaYfOXkWQ0Q1lxoEkgNgFLdt6w+sAeHN4NBMaqRnD8FujuUFvHwG/ULnQYG4bBP8Qso0SNKgmT9TXWdLZIXyRExEr4uq0eR3VTDQobRRmoBQvrocTwphs5zfZpyb7MZ8TlycFA92DLlcT+ZDQR2xa4li7pre6bMkS4EDzEGGSQL90h/w1Zv9Kvu4HaOtm1SHqkayDrMT0di7i8knuqErVBhUWwYS3h9mWEmb/Sn2U6VNb4ZjROdcYAl9/PYsm11fTm+hucj+Z3k/uLvH91fTyy37dW6frbgHCwHdwetk5/5Xv1+cXX3q78idgFMIsHPd22t5TpH2udxy/dsh+PLIXrMMjPwwbM7aCkJ7LmNlkOR8cbzVxasz6Rqb76onEKeVzc8L4ANuvhB2b/y1+E9KxEVuH8zAIHxt3lY0jq61W74mrnTjSnfde9pvYEPMZsJ7dnv4WXZ5Pzq5uptHp7fXt/Wd9C3LbMqgRNJ+Ne99V8dGBf6grfhRuV9yGV7fAUxvB8niG28JqvYIE0od/V23NFXSZHCtXwcerj9L3KuMaMMbh/y9gIFBbnxYEmCP+OyYZI5mKVtU+zd2cctfufRTCXeMHFOCR1/sb+4IjVrENAAA="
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

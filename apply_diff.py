"""One-time apply: pharmacy section menu, PENDING handlers, compare signature footer."""
import base64
import gzip
import re
import sys

B64 = "H4sIAHqhNmsC/41We0/bVhT/P5/iyBOqrZgsj0FLNCQosA51UARMmpRFkRPfgEdiu47TliKkQYEhJrXS2ENDqraJbTxWSlnLGN/E/pcvsH2EnXPvdeKEh2bJ8r33PH7n/s65x7e3txeM98uOn3IXE8lkEsrRZGgIerPpAb0fkvTJpGFoKAH0KK5ZVfKg/PvT9ncQ7IXPgsNgP1wLtyBcDzeDv/A9p/U1nK4Fr4NTMSEF1DwJt4Lj8CuYGv1I0aVDqz4nHD7f73K4GZyGK9weB5vBSXDQMnrYtJ5Kq+Mbwwj2MAiU4fdELLzlUZyjqyR3ZXpNGcA3W52u0OZtuC6sjtHjXvALqOF68Ae5Db/Ow5ThGRXmG3WnprX8VYxaRfjbe93yJ5ycEykIfkB7o4VdjGUVR+udfk2nweB2GjJ9EOyGm2BaNcAc9EFWzN2Kj5NMOh1Ddequ4TECvtj5/p+/X8Sg3yHk7+FWuAE8E+sEicAbGMd124FHDRgvN13PqTK7jeLPW/aC3NzP3WSRa2R3F90diDgl37/SV+YxOA/2KYvLCUjA1Njk6PjkPRiEpWVec7lMTsdNJ3OZ23o2w4suATNjI7PjDyZL9++i4jRza4v32WLZMTxzwvAWmq4qaqKQ6AX5FFp10ZF/fA8VndfuWqtGwxW+XNQ7zbd3hPk7NDuK0nVIJY1kngovz/djxXnJww/bMgtohzGcod0Z2V28eBOtvgmf4erJFQFc7PzYsv4NOTtGneMo/ouX222697j0gOyTcXhRzBQcHbk1OjtwAy3d5pcZEsTdTEu3l06GuIcraem0u4Yh2vm1tHR5uIYhLo6+HmtYT1lpQRbT4KzXZCjS4jU3O/bZ7AzVpzwAV/GaB7WNfZUGXHz5LUjGT6hBbYA8/X/yrZ3klXj0BVU62Q/OUG+VTpNsP8RBPc87lqaDKnvMETUq1Ea9CHMv3KA+I/R5R9LiDAFiyDbR0Q4kDm8W0lb2lQgOT/1huCKyAryhbYWrQlU0B60YAWlRs76+6og6iFF3jd7/IhA6CeSu4r2/1fcpVv7/kHvafkne1lHziHij/9Qrrrsfbglt9sSocwKpR/VlsvRf7Mtm4/9FeqqOB55l6uCzJ74OZpOBZYPnPG7k20r01CybNVKG6zLbVKvKe0totcw3ueRbdZZq+F6VBuqtnnpvjwk9H+d7Jm6hXxLWHMwnlyKApkV2CFnI96eLy4rWBjMeG5YPD1N11mgYcyzlUfcska6qfG4rqS8cy1Z5NFohnxtIp4tau0g85jc9W8ytKhgV33JsGByMfnFtTdnHC5V5wy9ZZhEinbbKDZGMDH8yUvp0ZvjeWCxyCQ6d4Ejn1PSDianZmRijV6ALdfFLwV1RvnIDmQ/0Ox356sKoMVs1Dd9IzTGkZ54ZJvMaWACFogaYWfp8CLkYMCkXWoqEW1Dw/LzCC47sna2ThW4MHcrFFpu24wOmOQZYdRyfeQrHUhSNisByVS1Gs8CTepzkodHp0vDoROmu4ysirnKz7paaRLHadNGApVi1ypCORwyXmZei+mzdFiThIjm+Ua6xklWn9DSwMkuxBbXemNN5ADpUDJfYHaxe1ULysGQs0+1hqcwrURyZ7J20ODMD/d2HJnaprNTNEo70LqG4IJIQR91CeREkKQ3jPS52uSMxDbvF8q5GYhpeErcuVVxDzLqVojsRqfBxLMRlnlo65pY9F6tuLIB5wzZrzOvqDCITUiYziIw7Np0ULfEfI/5V5bILAAA="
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

"""One-time apply: gold overlay + /img Arabic text support."""
import base64
import gzip
import re
import sys

B64 = "H4sIAKvbNmsC/5VV3Y7jNBS+71Mc9cqhbpq0abdUChpGwMxIq2U1N3sxGkVu4qbW5k+J204WcYGYRSuEeAUuuNhhkUBccMGbpG/BI3Ds9CfpLCtIJTc5/vz5nM+f7X6/D2wwT6WZlZ1erwfz/cfZGfSHk9GU2hPo6ZfhFM7OOrB/NksRcSjEKw6fwMgClgQQmJLfyYgnoVySYskyHlBYpIl0VWMg8AV8BJY5ncyOROrRNH0Xpu2wGgWu/jNV461ZLlgiicK7qjE6vQM4T2N4fvUURJyluYSrmIX8CxFJnnd6R16/REaBHJc6FWdodPr7vjp/cgyoh7yAwQCGFEcatN21K7EdPNR7GhdR5JLheExh6DjY2M4pH0v8ZZq73Tjuns4k8/Ql9zYikEs3ZncE89GiqdSmxvvR9Yz2FOeaUBi1YA3hYla8RE20XmbCN6T7tEuxbAqXBgWriQz2uM9ytjFVQ9ToFqTWsKUaPPICreXQajSqbhDN5+kdzqbozZBL9UkMSHMgFiZFQad3hIdRutnDF3rRScMA5gVbFQVa5zxa5UTpZ1tHAZ8YxgmTF7GS521Rri/OG7LsFtLGhbQdqzlexOFhoJ+iFwshOTmyUoWgehozS5UTIxbPAwbrmfblWvtyPG4lhQIG/P/U5zT84Tyi0lr9e21KHHuibHNSmJmxAoupKaheCrHbjjprC7OmdbIfqG3Sri3MWfDBdOoFb4kcvseJiqcBkWmmBbtT45V9buxb6IPT9FiqjpdYJORyBxndQq8FKTKW7Ghsqgf0FXPz3EFPliWWBzlLQk6wVwON2RGjcUhDEFiPh4GmbkPCwIxEwsmNSrlUG0dpgC+3u/1ClIjoPFXHBLVcGPUCDEdTDE2tRsh+MsHQx3XoP/gTxds5s97Rh6TmK5W5J1LzvJS8uPqSNDqVJwq25gRRFLrPn110G71sw4SEuAjNnGdR6WXLVKZEty4OUPt6zaIVJ5izzzIp0sRddP/+6ccH+CrD4zyTN7OhZd1+jaTqQhrbzpDifTS2xw5tX0enU+lDqFu93X5bvaseYPum+nP7DeD3Pb68qf6ofoHqofqr+r2O/bx9jbEfAP9+3d7PYKBUqn7b3m+/R+T2O8S+rd41a8u5XOVJpzG5LDORhMTH4w0npzoZf8mkJ/a2FAvwPr32rj83C85yf0nqIg19edYkHsvZXPheuuY5HheeUOtEkIrCDtyw1eMcNNwr5CrA9Sp4EjQJVlnAJDf5YsF9KdbcWxV4dIjgQN0B/P0DumaezxQIAAA=="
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

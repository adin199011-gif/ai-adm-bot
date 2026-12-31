"""One-time apply: text-card image guard + live heartbeat."""
import base64
import gzip
import re
import sys

B64 = "H4sIACWMNmsC/61W327bVBy+z1P8sIRmK7Zxuq5ARaFhdSGia6skQKcxWaf2SWPFPjb2cdvcIdGW0gvQnoCLXrQDwVSNgRB3ewr7LXgEfsdO3NRN1lWbI8X28e/vd77znaNpGpD3tgOuh8NavV6H7fHL8jJod+cbhvo+1PN7w4Dl5RqIK+aRG4bUgSVoPWh+ZlqbbXO1tWW1TT1OtmVJUoGrYAcJ40sNpfBxe5du7ywBB8KccmSxsBFXRHkSMehGCa1pI0fChvIAXIZevSCC/HF9o2sVyb/eaK90lMVaXVjbJBJlcbrPLdcnO1T3gmAQW547oFY+KixkrhTmrxk8L5YFHOTCrcwkxqcFGMHyebvZMTujXMr1LleJF9MSn5sDzcBJzNU9Yx7n6AOo48Nd8TCerPFF9ojLwfXDKNilVtgPeCAnoUM4FVPFBDYqRu3pTmAnPmVc77ketVxHuRqnSHw5hvH8kCPmtkcJK0C3ikFZBFUuIStK4MPQZTtymdOPd3S7T3ieqrRFPG6cRBEdEKmbDItqxhSZyDAq6NK99LF66GNF9NuExlzGEtXcrBoj78pxrL4b8yAayhO9qCAlMY2kwvHR4pxhGI+V27j7gUM99JcepS+y4/QifQrZUfoCskN8fp4dZ4ePpSkBqxOEfXqUjUDQ49Bzuawo8BHMLU5jiKghoqE3zAGUa9XwIKVn2ffpr+l5dpCdQPpndpQdA75fZCfpM0jP8fNBWfDo9S+8/w3//fLT+TdMmhbyVMS4yH4WEf7BwD/CRIjsO3j5W/o79vwEk/2Qnr38F/DjKaJxBulpjsWJwOZ5+odwOM1tjxCowryScTqhtVuwVLsFS0vyaW+BfNqbkU972+TTXoN8Y+ERuhDzxHEDPabMKZouuit0SKe9HrW5i/IkitdFHSV6b9D1G3R8iI0eZE/SZ+lT0a4Q2gXD+FBdgPqC0ZhT5+av6GxMOeE8knEPVYERH6XVJwMqB5G7o2Ah+KuTeMhscGgPrD4lEd+mWAAyJ5QV0D6G9YDRkcjs9VGAc4WfUB0eDSsahBRlKL+Wsy1X1OC67dhep/vUTjiVpftts9k1odv8dM2E1qrY+sDcanW6HfCxG8AdqWtudWGzjVtR+yF8YT5UYTcfU6apz5Xo1z/nq7213jHbXdhoQ9vcXGvex8Tr3Y1xPgyvwFfNtS/NDsh3SozuqPCJIqnTQ8p4kpC56+Miwj+UN1WZYjmrXDvwfSGKVz/3XEY8byaCthfEdNKH7tsUN0Izv7kBqziGJI6rW2HOBbEePEpDecHAaPiDS4rEHLtPQsEUj/ctu0/tgUzCcIIq42UmjifNlQetdau1cu2cUDC3YcznzG3M3cNjXfWA4AU7+h6JmJA96d0YegTp5+CCwHnpB7hCsEHLZb1gSVBytKzGHdgRThHKHokHMiqX7zKHRgWtsVzPtYmARHmFV0R3XbpnscQplLTqWJ+ZrrqMRkly9lc2t1l4lnlqM6byf99wpzEpCwAA"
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

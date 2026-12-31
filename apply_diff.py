"""One-time apply: LTR alignment for English lines in PDF."""
import base64
import gzip
import re
import sys

B64 = "H4sIALFvNmsC/51X227jNhB991cQ6otUy15dktQbVEB6QbB9KYrGwD64hkDLtCUsLQkik01aFOi39NP6JZ0hdbFkStksHyLKmjOXM8MZZrFYEPpuV8hl+TKbz+dk17zc3ZFFsHofur5P5nqzInd3MzJceVJwEpETfbY5y+3KIYeiIhXJclIVn4VzidhTSQGx2V5+UtDM1XCWP55YRSWzlaLb2YIYFmpb0rJk+d7emEVw/UYreqxomdqV5PGJVp8eS7vaJFuXJIzzOGV0T7IDWCdRRDzCuGDqi0s+knc6ygXxbxwUSsj3pA6W5nuCajTAstxxF7o1bdEZV4H8JIpamh+ZjV6NSG+d2dz0O1AZoxGhMzD/Uiu3ZlFcTxQLQJHQ56amZBwJ4ghWHLKlYLRKID/W5o9H78bzFvi4v99aLkpNeYBLSHBimthpBS0zTTUZSwY8ccHWsCrwN8cZN8C4jvXVIPh5FDE3xhF/fSRMJBiC8pdPOyzY7RvNWNaIwvMz2qIMnUHuMPw13XFmIwbOZsE/ZnuZimjTEL4l36ondAlWMip/h+YQ+WZtUFPyQb6AupkxBGWqFsCOF3reyvU9Mg89/9r1v+t1PA4ZyfJjFPjAXkkT9sNBsioKXS1Se7B75JxhLbaka/1WueNQySWtWC6jXbF/gQCyYyp/yff4i+eCgUPztqqZRLmYy8qsT1ZDjZRnx/x0qc/rG2vVK2fHDfQtKOGejVpN6o+pSP2eitQ3woNReNCHB0Z4OAoP+/BwAG+b8SW4S7tVJp0KgR/FxvoR2F6zZ2nB/DgUufyVnliEm3MLvv72kP3JIt9bXrttCfk3vZrp2pYhiCTtzOuB1BrcFXzvEgl+/FTwoooS/CuWH9izeretb+7VspqTrruH0QofWrkk+rwvGR0d6Ii/1ld9fIsklpnkbDI5ILUeq69z/gOvYz9Y9Q6wHzTJ0C3gve/6V9ACfO/aDa4vLj38Sd13slzdd3iWMwdmQLNfciGrrIRwIBCXhIO+VHIKczUi2IeH4ku9dQaQFEf1X/4tweACeMAhCOER/r0BV7b98Q880HO+zkfXmD0XTOA8g0F2pV4GXVxlHBMHisd09BE4tCbneavSNNWnYmiBrzk9Mr9SwVs2sWvUjOqtYhW3NbOve4Zp7GJBN/gw4SC7jFUtawYRIlJasvH8qztm8UkPfFUxYzo5e2IYENYkMDEbXCaK6qUZu4hxJr4/4HmobCyx8wLUNPZKTNADHslBYbnN4APXVWBC0kqKz5lMbeu/f/616uugHlOYt+BqcHXt+dNxjPbeon14q8lE3M5kM/aNxauOvKG29OWtc7Qz3PpmAI2wCco6mr6kss+tq3lo9gA/jXrRdKWBxcnE6Htkxx6ZR1iI9WDjVAgSr4vk5yKxH7JTyRns1gw28I8dsPg/a/jcLYIOAAA="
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

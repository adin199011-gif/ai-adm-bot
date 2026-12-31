"""One-time apply: mixed-line mojibake repair."""
import base64
import gzip
import re
import sys

B64 = "H4sIAExcNmsC/51UQWsTQRS+7694zmmW6W5JQQyBSgJNUajgIYK3MElmcdpkdpmdspub2oqgVxE9CSpUQQjSk3qzf2L22l/Qn9CZ2U3cJq3VvoV589689/i+b5gNggDo+iBWYTL1CCEwmAftNgSNjdtrjTtArN9oQrvtgf1GLALJEsplfxLv8gHdY1ixXLUgVdKH4K71LS8AYwihbZ6DPYbsCZMMHvW2gyZ0JB3wIWQ0NeOG8YiNwGx3qOIiaISmyyM3bgdMx2kME56b9JgLlvpuoh0IPAIRKzexVWasSab2pXDZErcpo2KKJ8DLLESxBBdhdHKA1gCdvHPre7fOfv+q/E/k+xV3a0pOa5G1yMHadFNDJix4jMYlcuSHJR2M9lUUNJF/sdegKtupGFW7W5sVlwuFNU6u7M8py4csUdB1jsdiqXFFiHrCXcmEyj0mU8PgWiWs/3j6/JuhQWraXyFsNdioRy5DQxZykhtKSf5FRnKlhORy+RYNCU1Tj5SxfSL9KMfZ0puoQ1jIkP1Vg1XaS+iy/6F+DYfl0StXkc0ZVjECFO7GXGDH1ndMsvndhmky5gqbGt8vfx33ujsP+73u4565NfMk9afiZXGoj4rXoL8UB1A8K15B5z50th7A2YfPb+H06RsoXuhjfaR/6JmtODT1M/3dJI7119A7B6/ttmLBBAAA"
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

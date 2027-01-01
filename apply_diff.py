"""One-time apply: /img also builds text cards. Idempotent; never blocks the bot run."""
import base64
import gzip
import re
import sys

B64 = "H4sIAPLoNmsC/32QTU7DMBCF9znFqKtUaVIhUSS6Cgsu0AtYbjxJrSZxcJxCloiCKsQtWLQUCcSCBTexb4OT/qpIeDOe8XvvG9n3faD9sVBBUTue58F414Qh+IOzwXnvAry2XkIYOrA79JZyBVmZBBKLtCYK75Tb0UvzoNd6BWahv8092H5uLwv9pd9Ar/SP/tzMXs2jnb2ALe9mPoQ+zxLQH2Zunq3SPFntUq873QNQoqpk7hzBVV3wPHEjkTfwXrtMNKGKcNZ1vEbHY2ieCM9ogkEqxLQkKZ9iuy2JqGRuIUVWqO5wY9iatvkH615PYqsnEm8qLJVriT34m3C6rk0kVyMyug5KpDKa7KBAc7ZlESrpmEdEzFCmtN5gT/L/+YpWTkpVMS4sJGfHAVXBqMIA4xgjxWdIqhJlwNk+2vkFzIEFdgYCAAA="
DIFF = gzip.decompress(base64.b64decode(B64)).decode("utf-8")

parts = re.split(r"(?m)^@@.*?@@.*$", DIFF)[1:]
text = open("bot.py", encoding="utf-8").read()
done = False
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
    if idx >= 0:
        text = text[:idx] + n + text[idx + len(o):]
        done = True
    elif n and n in text:
        print("already applied")
    else:
        print("HUNK NOT FOUND")
        sys.exit(1)
if done:
    compile(text, "bot.py", "exec")
    open("bot.py", "w", encoding="utf-8").write(text)
print("apply ok")

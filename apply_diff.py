"""One-time apply: clean markdown headings and LaTeX math in replies; /think plain text."""
import base64
import gzip
import re
import sys

B64 = "H4sIACSvNmsC/81SQW8SQRS+8ytepj3s7uysAkmLJCZ402i8tIcqS8miaEgKJQsclDTRliJBL/4FNS4lIuKmov6SN1d/ie/tFErTJr14cDeZmffm+773zZtRSkFwo7Lf9povUlJKqCyCQgFUZnMj426CTOZ0BgqFFPBXewZ7tUbVa7XDWtOyodYASzjCBeE4yVQul3lSSgk7bzj8hdV2J2yAECbFGnCbsl6rU7FCsWv5LccuOr4q+S1JAqHw039efQBaMtZOqStpxFqTNDAsqFeeBlDPQ917Hu53mtZNe2lTgjiXktdJiYtQOrNYF3xUTuZNckUjaUhYbe4FT6oWIVnAvoRaVvL9YqBe3lGPS9LvWsXd7kHJsf2Ds0NfLH0N/7LXKwmtbsZl/ZUerF6K8X/WqhTQzy8gm8tsuDmQ2Vw27d5KHgD/23fvPbxf3nq0RRUscysCP+o+jkEf4xRn+j3GgFN9qIf6EPQQJ7oHGOkebccY4WcOv+JcD/AEcLS6ZFAPf3NAS/yFMxyRwIkHYlkJf+o3ODMAQ42oNJHHhB4TegRJ7gdO8B1QdkJOyMex7vPGhCwmBK5FFimICZdQvumjhfKXJDEysD5VZN9DLhPjnEAsp1/jqe55wjT+XzUh0Y1h0YcYPzHNuJon44jbIf/Xdpx7i4g/5vp9PKXgLdCFRtSToQmIS8v5IpjqAVmiJpLsjPQG+J17GVFwxCYX2wN4EGxXd8BachyH/MIaD+s8+L5NlwLmJf8FmLI6x+YEAAA="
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
        print("HUNK NOT FOUND", o[:60])
        sys.exit(1)
    text = text[:idx] + n + text[idx + len(o):]
compile(text, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(text)
print("applied ok")

"""Apply a unified diff to bot.py with a small offset tolerance."""
import re
import sys

TARGET = "bot.py"


def main():
    path = sys.argv[1]
    with open(TARGET, encoding="utf-8") as fh:
        src = fh.read().splitlines(keepends=True)
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines(keepends=True)
    hunks = []
    cur = None
    for line in lines:
        if line.startswith("--- ") or line.startswith("+++ ") or line.startswith("diff --git") or line.startswith("index "):
            continue
        if line.startswith("@@"):
            m = re.match(r"@@ -(\d+)", line)
            cur = {"start": int(m.group(1)) - 1 if m else 0, "old": [], "new": []}
            hunks.append(cur)
            continue
        if cur is None:
            continue
        if line.startswith(" "):
            cur["old"].append(line[1:])
            cur["new"].append(line[1:])
        elif line.startswith("-"):
            cur["old"].append(line[1:])
        elif line.startswith("+"):
            cur["new"].append(line[1:])
    for h in hunks:
        old, new = h["old"], h["new"]
        n = len(old)
        pos = -1
        lo = max(0, h["start"] - 40)
        hi = min(len(src) - n + 1, h["start"] + 120)
        for i in range(lo, hi):
            if src[i:i + n] == old:
                pos = i
                break
        if pos == -1:
            print("apply_diff: hunk not found at", h["start"] + 1)
            return 1
        src[pos:pos + n] = new
    code = "".join(src)
    compile(code, TARGET, "exec")
    with open(TARGET, "w", encoding="utf-8") as fh:
        fh.write(code)
    print("apply_diff: ok size=%d" % len(code))
    return 0


if __name__ == "__main__":
    sys.exit(main())

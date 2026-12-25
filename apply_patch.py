"""Apply next.patch to bot.py with tolerant context matching.

git apply rejects the patch because a few blank context lines lost their
leading space; this applier treats empty lines as blank context and
compares lines ignoring trailing whitespace.
"""
import re
import sys

TARGET = "bot.py"


def parse_hunks(text):
    lines = text.splitlines()
    hunks = []
    cur = None
    for line in lines:
        if line.startswith("@@"):
            m = re.match(r"@@ -(\d+)", line)
            cur = {"start": int(m.group(1)) - 1 if m else 0, "old": [], "new": []}
            hunks.append(cur)
            continue
        if cur is None or line.startswith("---") or line.startswith("+++"):
            continue
        if line.startswith("+"):
            cur["new"].append(line[1:])
        elif line.startswith("-"):
            cur["old"].append(line[1:])
        elif line.startswith(" "):
            cur["old"].append(line[1:])
            cur["new"].append(line[1:])
        elif line.strip() == "":
            cur["old"].append("")
            cur["new"].append("")
    return [h for h in hunks if h["old"]]


def find_block(src, block, hint):
    n = len(block)
    want = [b.rstrip() for b in block]
    order = list(range(max(0, hint - 200), min(len(src) - n + 1, hint + 400)))
    order += [i for i in range(0, len(src) - n + 1) if i not in set(order)]
    for i in order:
        if [s.rstrip() for s in src[i:i + n]] == want:
            return i
    return -1


def main():
    with open(TARGET, encoding="utf-8") as fh:
        src = fh.read().splitlines()
    patch = sys.argv[1] if len(sys.argv) > 1 else "next.patch"
    with open(patch, encoding="utf-8") as fh:
        hunks = parse_hunks(fh.read())
    applied = 0
    skipped = 0
    shift = 0
    for h in hunks:
        pos = find_block(src, h["old"], h["start"] + shift)
        if pos == -1:
            print("apply_patch: hunk skipped at line", h["start"] + 1)
            skipped += 1
            continue
        src[pos:pos + len(h["old"])] = h["new"]
        shift += len(h["new"]) - len(h["old"])
        applied += 1
    code = "\n".join(src) + "\n"
    compile(code, TARGET, "exec")
    with open(TARGET, "w", encoding="utf-8") as fh:
        fh.write(code)
    print("apply_patch: ok applied=%d skipped=%d size=%d" % (applied, skipped, len(code)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

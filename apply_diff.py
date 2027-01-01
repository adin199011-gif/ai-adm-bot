"""One-time apply: widen photo_quiz caption regex (hamza variants)."""
import sys

s = open("photo_quiz.py", encoding="utf-8").read()
old_start = s.find("QUIZ_CAP_RE = re.compile(")
old_end = s.find("\n", s.find(", re.I", old_start) if ", re.I" in s[old_start:old_start+200] else old_start)
if old_start < 0:
    print("NOT FOUND")
    sys.exit(1)
# replace whole line(s) until the closing ", re.I,\n)"
end_marker = ", re.I,\n)"
if end_marker in s[old_start:old_start+400]:
    end_idx = s.find(end_marker, old_start) + len(end_marker)
else:
    end_idx = s.find("\n", old_start)
new = 'QUIZ_CAP_RE = re.compile(r"(?:[اأإ]متحن|[اأإ]ختبر|[اأإ]ختبار|[اأإ]متحان|[اأإ]سئلة|اسئلة|mcq|quiz|test\\s*me)", re.I)'
s = s[:old_start] + new + s[end_idx:]
compile(s, "photo_quiz.py", "exec")
open("photo_quiz.py", "w", encoding="utf-8").write(s)
print("applied ok")

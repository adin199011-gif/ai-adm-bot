"""One-time apply: reply in the message's language (drop Arabic-only wording)."""
import sys

t = open("bot.py", encoding="utf-8").read()

OLD = "اكتب بالعربية فقط دون خلط أحرف إنجليزية داخل الكلمات العربية."
NEW = ("اكتب بلغة رسالة المستخدم: إن كتب بالإنجليزية فأجب بالإنجليزية، وإن كتب بالعربية "
       "فأجب بالعربية دون خلط أحرف إنجليزية داخل الكلمات العربية. ")

if NEW in t:
    print("already applied")
    sys.exit(0)
if OLD not in t:
    print("HUNK NOT FOUND")
    sys.exit(1)
t = t.replace(OLD, NEW, 1)
compile(t, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(t)
print("applied ok")

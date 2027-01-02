"""One-time apply: smart_buttons sends a small dedicated buttons message (instant)."""
import sys

s = open("smart_buttons.py", encoding="utf-8").read()
OLD = '''    try:
        await sent_msg.edit_reply_markup(reply_markup=_buttons(_is_arabic(req_msg.chat_id, clean)))
    except Exception as e:
        if "not modified" not in str(e).lower():
            log.debug("smart_buttons attach skipped: %s", e)'''
NEW = '''    try:
        await req_msg.reply_text("👇", reply_markup=_buttons(_is_arabic(req_msg.chat_id, clean)))
    except Exception as e:
        log.debug("smart_buttons attach skipped: %s", e)'''
if "reply_text(\"👇\"" in s:
    print("already applied")
    sys.exit(0)
if OLD not in s:
    print("HUNK NOT FOUND")
    sys.exit(1)
s = s.replace(OLD, NEW, 1)
compile(s, "smart_buttons.py", "exec")
open("smart_buttons.py", "w", encoding="utf-8").write(s)
print("applied ok")

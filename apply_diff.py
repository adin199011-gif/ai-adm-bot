"""One-time fix: define full in _reply_chunks (NameError since the smart_buttons hook)."""
import sys

text = open("bot.py", encoding="utf-8").read()

OLD = '''    """Split cleanly on newlines/spaces under Telegram's 4096-char limit."""
    text = text or ""'''
NEW = '''    """Split cleanly on newlines/spaces under Telegram's 4096-char limit."""
    full = text or ""
    text = full'''

if "    full = text or \"\"\n    text = full" in text:
    print("already applied")
    sys.exit(0)
if OLD not in text:
    print("HUNK NOT FOUND")
    sys.exit(1)
text = text.replace(OLD, NEW, 1)
compile(text, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(text)
print("applied ok")

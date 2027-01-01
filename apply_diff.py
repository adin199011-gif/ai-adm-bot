"""One-time apply: /img builds text cards for summaries/phrases and routes Arabic text through the gold overlay. Idempotent; never blocks the bot run."""
import sys

OLD = """    await typing(context, msg.chat_id)
    await image_studio.send_image(msg, update.effective_user.id, prompt)


async def improve_photo(
"""

NEW = """    await typing(context, msg.chat_id)
    if text_image.looks_like_text_card(prompt):
        if await text_image.text_card_from_request(msg, prompt):
            add_history(msg.chat_id, "user", prompt[:2000])
            add_history(msg.chat_id, "model", "[صورة نص مرسوم]")
            return
    if _AR_RE.search(prompt) and await _arabic_overlay_image(msg, prompt):
        add_history(msg.chat_id, "user", prompt[:2000])
        add_history(msg.chat_id, "model", "[صورة مع كتابة عربية]")
        return
    if await image_studio.send_image(msg, update.effective_user.id, prompt):
        add_history(msg.chat_id, "user", prompt[:2000])
        add_history(msg.chat_id, "model", "[صورة مولّدة]")


async def improve_photo(
"""

text = open("bot.py", encoding="utf-8").read()
if NEW in text:
    print("already applied")
elif text.count(OLD) == 1:
    text = text.replace(OLD, NEW, 1)
    compile(text, "bot.py", "exec")
    open("bot.py", "w", encoding="utf-8").write(text)
    print("applied ok")
else:
    print("HUNK NOT FOUND")
sys.exit(0)

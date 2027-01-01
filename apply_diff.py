"""One-time apply: wire smart_buttons (follow-up buttons under long replies)."""
import sys

text = open("bot.py", encoding="utf-8").read()

if "smart_buttons" in text:
    print("already applied")
    sys.exit(0)

OLD1 = "import table_image\nimport text_image"
NEW1 = "import smart_buttons\nimport table_image\nimport text_image"

OLD2 = '''    chunks.append(text)
    for idx, part in enumerate(chunks):
        if idx == 0 and first_msg is not None:
            try:
                if first_msg.text != part:
                    if not await _safe_edit(first_msg, part):
                        await msg.reply_text(part)
                continue
            except Exception as e:
                if "not modified" in str(e).lower():
                    continue
                await msg.reply_text(part)
                continue
        if idx:
            await asyncio.sleep(0.3)
        await msg.reply_text(part)'''

NEW2 = '''    chunks.append(text)
    last_msg = None
    for idx, part in enumerate(chunks):
        if idx == 0 and first_msg is not None:
            try:
                if first_msg.text != part:
                    if await _safe_edit(first_msg, part):
                        last_msg = first_msg
                    else:
                        last_msg = await msg.reply_text(part)
                else:
                    last_msg = first_msg
                continue
            except Exception as e:
                if "not modified" in str(e).lower():
                    last_msg = first_msg
                    continue
                last_msg = await msg.reply_text(part)
                continue
        if idx:
            await asyncio.sleep(0.3)
        last_msg = await msg.reply_text(part)
    try:
        await smart_buttons.maybe_attach(msg, last_msg, full)
    except Exception as e:
        log.debug("smart_buttons attach failed: %s", e)'''

OLD3 = "    app.add_handler(CallbackQueryHandler(on_callback))"
NEW3 = "    smart_buttons.register(app, sys.modules[__name__])\n    app.add_handler(CallbackQueryHandler(on_callback))"

for o, n in ((OLD1, NEW1), (OLD2, NEW2), (OLD3, NEW3)):
    if o not in text:
        print("HUNK NOT FOUND:", o[:50])
        sys.exit(1)
    text = text.replace(o, n, 1)

compile(text, "bot.py", "exec")
open("bot.py", "w", encoding="utf-8").write(text)
print("applied ok")

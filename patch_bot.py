"""Idempotent patches applied to bot.py before each run.

Removes duplicated blocks, blocks banned users, saves wrong quiz answers
and adds /review and /note.
"""
import sys

PATCH_MARK = "# patched: ban+review"


def main():
    path = "bot.py"
    with open(path, encoding="utf-8") as fh:
        code = fh.read()
    changed = False

    # 1) drop duplicated function blocks (build_rich_pdf ... build_rich_pdf)
    s = code.find("async def build_rich_pdf")
    e = code.find("async def build_rich_pdf", s + 10) if s != -1 else -1
    if s != -1 and e != -1:
        code = code[:s] + code[e:]
        changed = True

    if PATCH_MARK not in code:
        old_allowed = '''def allowed(update: Update) -> bool:
    if not ALLOWED_USER_IDS:
        return True
    user = update.effective_user
    return user is not None and user.id in ALLOWED_USER_IDS


async def deny(update: Update) -> None:
    if update.message:
        await update.message.reply_text(
            f"هذا البوت خاص. رقم حسابك: {update.effective_user.id if update.effective_user else '؟'}"
        )
'''
        new_allowed = '''def allowed(update: Update) -> bool:
    user = update.effective_user
    if user is not None and is_banned(user.id):
        return False
    if not ALLOWED_USER_IDS:
        return True
    return user is not None and user.id in ALLOWED_USER_IDS


async def deny(update: Update) -> None:
    if update.effective_user is not None and is_banned(update.effective_user.id):
        return
    if update.message:
        await update.message.reply_text(
            f"هذا البوت خاص. رقم حسابك: {update.effective_user.id if update.effective_user else '؟'}"
        )
'''
        if code.count(old_allowed) == 1:
            code = code.replace(old_allowed, new_allowed)
            changed = True

        helpers = '''


def _wrong_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS wrongq ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, topic TEXT, "
        "payload TEXT NOT NULL, ts REAL NOT NULL)"
    )


def save_wrong(user_id: int, topic: str, qs: list) -> None:
    import json

    try:
        conn = _db()
        try:
            _wrong_db(conn)
            conn.execute(
                "INSERT INTO wrongq (user_id, topic, payload, ts) VALUES (?, ?, ?, ?)",
                (user_id, (topic or "عام")[:120], json.dumps(qs, ensure_ascii=False), time.time()),
            )
            conn.execute(
                "DELETE FROM wrongq WHERE id NOT IN (SELECT id FROM wrongq ORDER BY id DESC LIMIT 300)"
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        log.exception("save_wrong failed")


def pop_wrong(user_id: int, limit: int = 5) -> list:
    import json

    out: list = []
    used: list = []
    conn = _db()
    try:
        _wrong_db(conn)
        rows = conn.execute(
            "SELECT id, payload FROM wrongq WHERE user_id = ? ORDER BY id DESC LIMIT 20",
            (user_id,),
        ).fetchall()
        for rid, payload in rows:
            try:
                qs = json.loads(payload)
            except Exception:
                continue
            for q in qs:
                if len(out) < limit and isinstance(q, dict) and q.get("opts"):
                    out.append(q)
                    if rid not in used:
                        used.append(rid)
            if len(out) >= limit:
                break
        if used:
            conn.execute(
                "DELETE FROM wrongq WHERE id IN (%s)" % ",".join("?" * len(used)), tuple(used)
            )
        conn.commit()
    finally:
        conn.close()
    return out


def parse_when(token: str):'''
        if "\n\ndef parse_when(token: str):" in code and "_wrong_db" not in code:
            code = code.replace("\n\ndef parse_when(token: str):", helpers, 1)
            changed = True

        old_cb = '''    data = q.data or ""
    if data.startswith("qa:"):'''
        new_cb = '''    data = q.data or ""
    if update.effective_user is not None and not allowed(update):
        return
    if data.startswith("qa:"):'''
        if code.count(old_cb) == 1:
            code = code.replace(old_cb, new_cb)
            changed = True

        old_fin = '''                add_result(uid, st.get("topic") or "عام", st["score"], len(st["qs"]))'''
        new_fin = '''                add_result(uid, st.get("topic") or "عام", st["score"], len(st["qs"]))
                if st.get("wrong"):
                    save_wrong(uid, st.get("topic") or "عام", st["wrong"])'''
        if code.count(old_fin) == 1:
            code = code.replace(old_fin, new_fin)
            changed = True

        old_end = '''            await q.message.reply_text(
                f"🏁 خلص الاختبار — نتيجتك {st['score']} من {len(st['qs'])}"
            )'''
        new_end = '''            tail = "" if st["score"] == len(st["qs"]) else "\nأخطاؤك محفوظة — اكتب /review ونراجعها سوا"
            await q.message.reply_text(
                f"🏁 خلص الاختبار — نتيجتك {st['score']} من {len(st['qs'])}" + tail
            )'''
        if code.count(old_end) == 1:
            code = code.replace(old_end, new_end)
            changed = True

        anchor = '''    QUIZ_STATE[msg.chat_id] = {"qs": qs, "i": 0, "score": 0, "topic": topic[:80]}
    await msg.reply_text(f"🎯 اختبار {len(qs)} أسئلة — اختر الجواب من الأزرار")
    await send_quiz_question(context, msg.chat_id, QUIZ_STATE[msg.chat_id])
'''
        review = anchor + '''

async def cmd_review(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return await deny(update)
    touch_user(update)
    msg = update.message
    uid = update.effective_user.id
    qs = pop_wrong(uid, 5)
    if not qs:
        await msg.reply_text(
            "ما عندك أخطاء محفوظة. أي اختبار تخلصه بأخطاء تنحفظ تلقائياً، وبعدين /review يراجعك بيها."
        )
        return
    QUIZ_STATE[msg.chat_id] = {"qs": qs, "i": 0, "score": 0, "topic": "مراجعة الأخطاء"}
    await msg.reply_text(f"🔁 نراجع أخطاءك — {len(qs)} أسئلة كنت غلط بيها")
    await send_quiz_question(context, msg.chat_id, QUIZ_STATE[msg.chat_id])
'''
        if "async def cmd_review" not in code and code.count(anchor) == 1:
            code = code.replace(anchor, review, 1)
            changed = True

        anchor2 = '''    app.add_handler(CommandHandler("quiz", cmd_quiz))'''
        add2 = '''    app.add_handler(CommandHandler("quiz", cmd_quiz))
    app.add_handler(CommandHandler("review", cmd_review))
    app.add_handler(CommandHandler("note", cmd_save))'''
        if code.count(anchor2) == 1 and 'CommandHandler("review"' not in code:
            code = code.replace(anchor2, add2)
            changed = True

        h1 = "• /progress: تقدمك في الاختبارات ونقاط الضعف"
        if h1 in code and "/review:" not in code:
            code = code.replace(h1, "• /review: يراجعك بأسئلة كنت غلط بيها\n" + h1)
            changed = True
        h2 = "• /save نص (أو رُدّ على رسالة): يحفظ ملخص؛ /notes يعرض ملخصاتك"
        if h2 in code:
            code = code.replace(h2, "• /save أو /note نص (أو رُدّ على رسالة): يحفظ ملخص؛ /notes يعرض ملخصاتك")
            changed = True

        code += "\n" + PATCH_MARK + "\n"

    compile(code, path, "exec")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(code)
    print("patch_bot: ok, changed=%s, size=%d" % (changed, len(code)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

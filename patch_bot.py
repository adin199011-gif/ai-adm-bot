"""Idempotent text patches applied to bot.py before each run.

Keeps the repo's bot.py untouched on disk between runs and fixes/extends it
at startup: removes duplicated blocks, enforces bans, adds /review and /note,
and applies the second round of fixes (quiz answers, pdf routing, long replies,
Arabic letters, link guard).
"""
import sys

PATCH_MARK = "# patched: ban+review"
FIX2_MARK = "# patched: fixes2"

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
        # 2) bans block banned users from every handler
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

        # 3) wrong-answer store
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

        # 4) callback ignores banned users
        old_cb = '''    data = q.data or ""
    if data.startswith("qa:"):'''
        new_cb = '''    data = q.data or ""
    if update.effective_user is not None and not allowed(update):
        return
    if data.startswith("qa:"):'''
        if code.count(old_cb) == 1:
            code = code.replace(old_cb, new_cb)
            changed = True

        # 5) save wrong answers at the end of a quiz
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
        new_end = '''            tail = "" if st["score"] == len(st["qs"]) else (chr(10) + "أخطاؤك محفوظة — اكتب /review ونراجعها سوا")
            await q.message.reply_text(
                f"🏁 خلص الاختبار — نتيجتك {st['score']} من {len(st['qs'])}" + tail
            )'''
        if code.count(old_end) == 1:
            code = code.replace(old_end, new_end)
            changed = True

        # 6) /review command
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
            code = code.replace(h1, "• /review: يراجعك بأسئلة كنت غلط بيها" + chr(10) + h1)
            changed = True
        h2 = "• /save نص (أو رُدّ على رسالة): يحفظ ملخص؛ /notes يعرض ملخصاتك"
        if h2 in code:
            code = code.replace(h2, "• /save أو /note نص (أو رُدّ على رسالة): يحفظ ملخص؛ /notes يعرض ملخصاتك")
            changed = True

        code += "\n" + PATCH_MARK + "\n"

    if FIX2_MARK not in code:
        # 7) parse_quiz: accept "الإجابة الصحيحة: ج" and drop questions with no answer
        old_re = '''        ma = re.match(
            r"^(?:الإجابة|الجواب|الحل|Answer|Correct)\\s*[:：]?\\s*[\\(\\[]?([أ-دA-D])[\\)\\]]?",
            line,
            re.I,
        )'''
        new_re = '''        ma = re.match(
            r"^(?:الإجابة|الجواب|الحل|Answer|Correct)(?:\\s+(?:الصحيحة|الصحيح|answer))?"
            r"\\s*[:：]?\\s*[\\(\\[]?([أ-دA-D])(?![\\w])",
            line,
            re.I,
        )'''
        if code.count(old_re) == 1:
            code = code.replace(old_re, new_re)
            changed = True

        old_good = '''    good = []
    for q in qs:
        if len(q["opts"]) >= 2:
            if q["ans"] is None or q["ans"] >= len(q["opts"]):
                q["ans"] = 0
            good.append(q)
    return good'''
        new_good = '''    good = []
    for q in qs:
        if len(q["opts"]) >= 2 and q["ans"] is not None and q["ans"] < len(q["opts"]):
            good.append(q)
    return good'''
        if code.count(old_good) == 1:
            code = code.replace(old_good, new_good)
            changed = True

        # 8) pdf routing bug: "and not is_image_request" was inside any()
        old_pdf = '''    if "pdf" in low and any(
        k in text
        for k in ("ملخص", "ملف", "سوي", "سويلي", "اعمل", "اعملي", "اريد", "أريد", "طلع", "حول")
        and not is_image_request(text)
    ):'''
        new_pdf = '''    if (
        "pdf" in low
        and not is_image_request(text)
        and any(
            k in text
            for k in ("ملخص", "ملف", "سوي", "سويلي", "اعمل", "اعملي", "اريد", "أريد", "طلع", "حول")
        )
    ):'''
        if code.count(old_pdf) == 1:
            code = code.replace(old_pdf, new_pdf)
            changed = True

        # 9) fix_arabic_letters: space instead of deleting the letter
        old_fix = '''def fix_arabic_letters(text: str) -> str:
    return _LATIN_IN_AR.sub("", text)'''
        new_fix = '''def fix_arabic_letters(text: str) -> str:
    out = _LATIN_IN_AR.sub(" ", text)
    return re.sub(r"[ \\t]{2,}", " ", out)'''
        if code.count(old_fix) == 1:
            code = code.replace(old_fix, new_fix)
            changed = True

        # 10) long replies split (Telegram limit is 4096)
        helper = '''async def reply_long(msg, text: str) -> None:
    text = text or ""
    if len(text) <= 3990:
        await msg.reply_text(text)
        return
    for i in range(0, len(text), 3990):
        part = text[i:i + 3990]
        if i:
            await asyncio.sleep(0.3)
        await msg.reply_text(part)


async def typing(context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> None:'''
        if "async def reply_long" not in code and code.count("async def typing(context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> None:") == 1:
            code = code.replace(
                "async def typing(context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> None:", helper, 1
            )
            changed = True
        if code.count("    await msg.reply_text(answer)\n") >= 1:
            code = code.replace("    await msg.reply_text(answer)\n", "    await reply_long(msg, answer)\n")
            changed = True

        # 11) link guard: no localhost/private addresses in links
        guard = '''BLOCKED_HOST_RE = re.compile(
    r"^(localhost|127\\.|10\\.|192\\.168\\.|169\\.254\\.|0\\.|172\\.(1[6-9]|2[0-9]|3[01])\\.|\\[?::1\\]?)",
    re.I,
)


def url_allowed(url: str) -> bool:
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
    except Exception:
        return False
    if not host or host.endswith(".local") or host.endswith(".internal"):
        return False
    return not BLOCKED_HOST_RE.match(host)


async def on_link(update: Update, context: ContextTypes.DEFAULT_TYPE, url: str) -> None:'''
        old_link = "async def on_link(update: Update, context: ContextTypes.DEFAULT_TYPE, url: str) -> None:"
        if "def url_allowed" not in code and code.count(old_link) == 1:
            code = code.replace(old_link, guard, 1)
            changed = True
        old_link_body = '''    msg = update.message
    chat_id = msg.chat_id
    await msg.reply_text("⏳ أنزّل الرابط وأقراه...")'''
        new_link_body = '''    msg = update.message
    chat_id = msg.chat_id
    if not url_allowed(url):
        await msg.reply_text("هذا الرابط مو مسموح (عنوان داخلي).")
        return
    await msg.reply_text("⏳ أنزّل الرابط وأقراه...")'''
        if code.count(old_link_body) == 1:
            code = code.replace(old_link_body, new_link_body)
            changed = True

        code += "\n" + FIX2_MARK + "\n"

    try:
        compile(code, path, "exec")
    except SyntaxError as exc:
        print("patch_bot: FAILED syntax: %s" % exc)
        return 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(code)
    print("patch_bot: ok, changed=%s, size=%d, review=%s, fixes2=%s" % (changed, len(code), "cmd_review" in code, FIX2_MARK in code))
    return 0

if __name__ == "__main__":
    sys.exit(main())

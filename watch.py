#!/usr/bin/env python3
"""BuildControl watchdog — runs on a schedule in GitHub Actions.

The NAS updates the repository variable HEARTBEAT every 10 minutes: {"at": <unix>, "on": true, "quiet": <unix|0>}.
If it goes silent for 45 minutes -> ONE Telegram message (with "remind me in 1h / 3h / tomorrow" and "quiet until it's back").
At most 3 messages per day. The "back" message is sent by the NAS itself (it knows exactly how long it was off).
State lives in state.json in this repo (committed only when it changes). Nothing secret is printed.
"""
import json, os, sys, time, urllib.request, urllib.parse
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

IL = ZoneInfo("Asia/Jerusalem")
DOWN_AFTER = 45 * 60      # silence that counts as "down"
UP_AFTER = 20 * 60        # fresh heartbeat again -> back up
PEEK_AFTER = 15 * 60      # only read button presses when the NAS is (probably) not listening
MAX_PER_DAY = 3
KEEPALIVE_DAYS = 20       # GitHub disables schedules after 60 quiet days

RLM = "‏"
BUTTONS = [[{"text": "⏰ בעוד שעה", "callback_data": "wd:1h"}, {"text": "⏰ בעוד 3 שעות", "callback_data": "wd:3h"}],
           [{"text": "⏰ מחר ב-08:00", "callback_data": "wd:tom"}, {"text": "🔕 שקט עד שיחזור", "callback_data": "wd:quiet"}]]


def il(ts):
    return datetime.fromtimestamp(ts, IL)


def hhmm(ts, now):
    d = il(ts)
    return d.strftime("%H:%M") if d.date() == il(now).date() else d.strftime("%d/%m %H:%M")


def duration(sec):
    m = int(sec // 60)
    if m < 60:
        return f"{m} דקות"
    h, m = divmod(m, 60)
    hs = "שעה" if h == 1 else "שעתיים" if h == 2 else f"{h} שעות"
    return hs if m == 0 else f"{hs} ו-{m} דקות"


def tomorrow_8(now):
    d = il(now)
    t = d.replace(hour=8, minute=0, second=0, microsecond=0)
    if d >= t:
        t += timedelta(days=1)
    return t.timestamp()


def fresh_state():
    return {"down": False, "since": 0, "remind_at": 0, "quiet_back": False, "day": "", "sent": 0, "handled": [], "kept": ""}


def decide(hb, state, now, presses=()):
    """Pure logic. Returns (state, messages[, answers]). messages = list of html strings; answers = [(callback_id, text)]."""
    st = dict(fresh_state(), **(state or {}))
    msgs, answers = [], []
    at = (hb or {}).get("at")
    if not isinstance(at, (int, float)) or at <= 0:
        return st, msgs, answers                       # not connected yet
    age = now - at
    today = il(now).strftime("%Y-%m-%d")
    if st["day"] != today:
        st["day"], st["sent"] = today, 0

    for cid, data in presses:                           # button presses while the NAS is off
        if cid in st["handled"]:
            continue
        st["handled"] = (st["handled"] + [cid])[-50:]
        if data == "wd:1h":
            st["remind_at"] = now + 3600; answers.append((cid, f"אזכיר ב-{hhmm(now + 3600, now)} אם עדיין כבוי"))
        elif data == "wd:3h":
            st["remind_at"] = now + 3 * 3600; answers.append((cid, f"אזכיר ב-{hhmm(now + 3 * 3600, now)} אם עדיין כבוי"))
        elif data == "wd:tom":
            st["remind_at"] = tomorrow_8(now); answers.append((cid, "אזכיר מחר ב-08:00 אם עדיין כבוי"))
        elif data == "wd:quiet":
            st["quiet_back"] = True; st["remind_at"] = 0; answers.append((cid, "שקט — ההודעה הבאה כשה-NAS יחזור"))

    silent = hb.get("on") is False or (hb.get("quiet") or 0) > now
    can_send = not silent and st["sent"] < MAX_PER_DAY

    if age >= DOWN_AFTER:
        if not st["down"]:
            st.update(down=True, since=at, remind_at=0, quiet_back=False)
            if can_send:
                msgs.append(f"{RLM}⚠️ <b>ה-NAS לא מדווח</b>\n{RLM}מאז {hhmm(at, now)} ({duration(age)}). אולי הפסקת חשמל או אינטרנט.\n"
                            f"{RLM}עד שיחזור — המצלמות לא מצלמות והתראות לא נשלחות.")
        elif st["remind_at"] and now >= st["remind_at"] and not st["quiet_back"]:
            st["remind_at"] = 0
            if can_send:
                msgs.append(f"{RLM}⚠️ <b>ה-NAS עדיין לא מדווח</b>\n{RLM}מאז {hhmm(st['since'], now)} ({duration(now - st['since'])}).")
    elif age < UP_AFTER and st["down"]:
        st.update(down=False, remind_at=0, quiet_back=False)   # the NAS sends "back" itself
    st["sent"] += len(msgs)
    return st, msgs, answers


# ── I/O ────────────────────────────────────────────────────────────────

def tg(method, token, **params):
    data = urllib.parse.urlencode({k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in params.items()}).encode()
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/{method}", data=data, timeout=20) as r:
        return json.load(r)


def peek_presses(token, chat, now):
    # getUpdates WITHOUT offset (doesn't consume) and WITHOUT allowed_updates (that setting is persistent and would break the NAS bot)
    res = tg("getUpdates", token, timeout=0, limit=100).get("result", [])
    out = []
    for u in res:
        cq = u.get("callback_query") or {}
        msg = cq.get("message") or {}
        if str((msg.get("chat") or {}).get("id")) != str(chat):
            continue
        data = cq.get("data") or ""
        if data.startswith("wd:") and now - (msg.get("date") or 0) < 3 * 86400:
            out.append((cq.get("id"), data))
    return out


def main():
    token, chat = os.environ.get("TELEGRAM_TOKEN", "").strip(), os.environ.get("TELEGRAM_CHAT", "").strip()
    try:
        hb = json.loads(os.environ.get("HEARTBEAT") or "{}")
    except ValueError:
        hb = {}
    try:
        with open("state.json", encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = fresh_state()
    now = time.time()
    if os.environ.get("WATCH_TEST") == "true":
        # manual run from the Actions tab: proves both secrets work
        at = hb.get("at") if isinstance(hb, dict) else None
        last = f"דיווח אחרון מה-NAS: {hhmm(at, now)}" if isinstance(at, (int, float)) and at > 0 else "עוד לא התקבל דיווח מה-NAS"
        tg("sendMessage", token, chat_id=chat, text=f"{RLM}✅ <b>השומר מחובר</b>\n{RLM}{last}.", parse_mode="HTML")
        print("test sent")
        return 0
    presses = []
    at = hb.get("at") if isinstance(hb, dict) else None
    if token and chat and isinstance(at, (int, float)) and now - at >= PEEK_AFTER:
        try:
            presses = peek_presses(token, chat, now)
        except Exception as e:  # noqa: BLE001
            print("peek failed:", type(e).__name__)
    new, msgs, answers = decide(hb if isinstance(hb, dict) else {}, state, now, presses)
    for cid, text in answers:
        try:
            tg("answerCallbackQuery", token, callback_query_id=cid, text=text)
        except Exception:  # noqa: BLE001  (an old button can no longer be answered — fine)
            pass
    for html in msgs:
        if not (token and chat):
            print("no Telegram secrets — message not sent"); break
        try:
            tg("sendMessage", token, chat_id=chat, text=html, parse_mode="HTML", reply_markup={"inline_keyboard": BUTTONS})
        except Exception as e:  # noqa: BLE001
            print("send failed:", type(e).__name__); new["sent"] -= 1
    kept = new.get("kept") or ""
    if not kept or (datetime.now(IL).date() - datetime.strptime(kept, "%Y-%m-%d").date()).days >= KEEPALIVE_DAYS:
        new["kept"] = datetime.now(IL).strftime("%Y-%m-%d")
    if new != state:
        with open("state.json", "w", encoding="utf-8") as f:
            json.dump(new, f, ensure_ascii=False, indent=1)
    print("down" if new.get("down") else "ok")


if __name__ == "__main__":
    sys.exit(main())

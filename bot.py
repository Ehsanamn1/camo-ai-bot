#!/usr/bin/env python3
"""Camo AI (Albert) - GitHub Actions poll-window runner. Stdlib only."""
import os, json, time, urllib.request, urllib.error, urllib.parse

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
GKEY = os.environ["GOOGLE_API_KEY"]
ALBERT = os.environ["ALBERT_SYSTEM"]
OWNER = int(os.environ.get("OWNER_CHAT_ID", "1714818048"))
BASE = "https://api.telegram.org/bot" + TOKEN
GEMINI = ("https://generativelanguage.googleapis.com/v1beta/models/"
          "gemini-3.5-flash-lite:generateContent?key=" + GKEY)
OFFSET_FILE = "offset.txt"
HISTORY_FILE = "history.json"
WINDOW = int(os.environ.get("POLL_WINDOW", "280"))

def log(*a):
    print(*a, flush=True)

def load_history():
    try:
        h = json.load(open(HISTORY_FILE, encoding="utf-8"))
        return h if isinstance(h, dict) else {}
    except Exception:
        return {}

def save_history(h):
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(h, f, ensure_ascii=False)
    except Exception as e:
        log("history save error:", e)

def ask_albert(prompt, history=None):
    contents = []
    for e in (history or [])[-40:]:
        role = "model" if e.get("role") == "model" else "user"
        t = str(e.get("text", ""))[:4000]
        if t:
            contents.append({"role": role, "parts": [{"text": t}]})
    contents.append({"role": "user", "parts": [{"text": str(prompt)[:4000]}]})
    payload = {
        "systemInstruction": {"parts": [{"text": ALBERT}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.85, "maxOutputTokens": 4096},
    }
    req = urllib.request.Request(GEMINI, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        j = json.loads(r.read().decode())
    t = j["candidates"][0]["content"]["parts"][0]["text"]
    return str(t)

def send(chat_id, text):
    data = json.dumps({"chat_id": chat_id, "text": str(text)[:4090]}).encode()
    req = urllib.request.Request(BASE + "/sendMessage", data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode()).get("ok", False)
    except Exception as e:
        log("send error:", e)
        return False

def get_updates(offset):
    url = (BASE + "/getUpdates?offset=" + str(offset) +
           "&timeout=30&allowed_updates=" + urllib.parse.quote('["message"]'))
    with urllib.request.urlopen(url, timeout=45) as r:
        return json.loads(r.read().decode())

def load_offset():
    try:
        return int(open(OFFSET_FILE).read().strip())
    except Exception:
        return None

def save_offset(v):
    with open(OFFSET_FILE, "w") as f:
        f.write(str(v))

def reply_context(m):
    rpl = m.get("reply_to_message") or {}
    rt = rpl.get("text") or rpl.get("caption") or ""
    if not rt:
        return ""
    who = rpl.get("from", {}).get("first_name") or rpl.get("from", {}).get("username") or "پیام قبلی"
    return "[کاربر به این پیام ریپلای زده (" + str(who) + "):]\n«" + str(rt)[:1500] + "»\n\n"

def handle(u, off, history):
    off = u["update_id"]
    save_offset(off)
    m = u.get("message") or {}
    text = m.get("text") or ""
    if not text:
        return off
    chat = m.get("chat", {}).get("id", OWNER)
    log("msg from", chat, ":", text[:80])
    user_text = reply_context(m) + text
    key = str(chat)
    hist = history.get(key) or []
    try:
        reply = ask_albert(user_text, hist)
    except Exception as e:
        log("gemini error:", e)
        reply = "یه مشکلی پیش اومد، دوباره بفرست."
    reply = reply.strip()[:4090]
    hist.append({"role": "user", "text": user_text[:4000]})
    hist.append({"role": "model", "text": reply[:4000]})
    history[key] = hist[-60:]
    save_history(history)
    send(chat, reply)
    if chat != OWNER:
        who = ((m.get("from", {}).get("first_name") or "") + " " +
               (m.get("from", {}).get("last_name") or "")).strip() or "Unknown"
        send(OWNER, "📨 پیام جدید از " + who + " (id: " + str(chat) + "):\n💬 " +
             text[:1000] + "\n\n🤖 جواب آلبرت:\n" + reply[:1500])
    return off

def self_test():
    log("SELF TEST (identity + memory)")
    try:
        hist = []
        q1 = "بگو کی هستی، اسم رباتت چیه و برای کی کار می‌کنی؟ (کامل و روان)"
        r1 = ask_albert(q1, hist)
        hist.append({"role": "user", "text": q1})
        hist.append({"role": "model", "text": r1})
        q2 = "یه چیزی حفظ کن: رنگ مورد علاقه‌ام آبیه و اسمم احسانه."
        r2 = ask_albert(q2, hist)
        hist.append({"role": "user", "text": q2})
        hist.append({"role": "model", "text": r2})
        q3 = "بگو اسم من چیه و رنگ مورد علاقه‌م چیه؟"
        r3 = ask_albert(q3, hist)
        msg = ("✅ تست کامل Camo AI (هویت + حافظه)\n\n"
               "۱) معرفی:\n" + str(r1).strip()[:900] +
               "\n\n۲) حافظه — پرسش: " + q3 + "\nجواب: " + str(r3).strip()[:600])
        ok = send(OWNER, msg)
        log("self test sent:", ok)
    except Exception as e:
        log("self test error:", e)
        send(OWNER, "❌ تست Camo AI شکست خورد: " + str(e)[:200])

def main():
    if os.environ.get("SELF_TEST") == "1":
        self_test()
        return
    history = load_history()
    off = load_offset()
    if off is None:
        last = -1
        try:
            while True:
                resp = get_updates(0 if last < 0 else last + 1)
                result = resp.get("result", [])
                if not result:
                    break
                for u in result:
                    last = u["update_id"]
                if len(result) < 100:
                    break
        except Exception as e:
            log("bootstrap error:", e)
        save_offset(last)
        log("bootstrapped, offset =", last)
        return
    deadline = time.time() + WINDOW
    while time.time() < deadline:
        try:
            resp = get_updates(off + 1)
        except urllib.error.HTTPError as e:
            if e.code == 409:
                log("409 conflict - another poller; retrying")
                time.sleep(5)
                continue
            log("getUpdates HTTP", e.code)
            time.sleep(4)
            continue
        except Exception as e:
            log("getUpdates error:", e)
            time.sleep(4)
            continue
        for u in resp.get("result", []):
            try:
                off = handle(u, off, history)
            except Exception as e:
                log("handle error:", e)
        time.sleep(1)
    save_offset(off)
    log("window done, offset =", off)

if __name__ == "__main__":
    main()

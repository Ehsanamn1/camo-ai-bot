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
WINDOW = int(os.environ.get("POLL_WINDOW", "50"))

def log(*a):
    print(*a, flush=True)

def ask_albert(prompt):
    payload = {
        "systemInstruction": {"parts": [{"text": ALBERT}]},
        "contents": [{"parts": [{"text": str(prompt)[:4000]}]}],
        "generationConfig": {"temperature": 0.85, "maxOutputTokens": 2000},
    }
    req = urllib.request.Request(GEMINI, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=55) as r:
        j = json.loads(r.read().decode())
    t = j["candidates"][0]["content"]["parts"][0]["text"]
    return str(t)

def send(chat_id, text):
    data = json.dumps({"chat_id": chat_id, "text": str(text)[:4000]}).encode()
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

def handle(u, off):
    off = u["update_id"]
    save_offset(off)
    m = u.get("message") or {}
    text = m.get("text") or ""
    if not text:
        return off
    chat = m.get("chat", {}).get("id", OWNER)
    log("msg from", chat, ":", text[:80])
    try:
        reply = ask_albert(text)
    except Exception as e:
        log("gemini error:", e)
        reply = "یه مشکلی پیش اومد، دوباره بفرست."
    reply = reply.strip()[:4000]
    send(chat, reply)
    if chat != OWNER:
        who = ((m.get("from", {}).get("first_name") or "") + " " +
               (m.get("from", {}).get("last_name") or "")).strip() or "Unknown"
        send(OWNER, "📨 پیام جدید از " + who + " (id: " + str(chat) + "):\n💬 " +
             text[:1000] + "\n\n🤖 جواب آلبرت:\n" + reply[:1500])
    return off

def self_test():
    log("SELF TEST")
    try:
        reply = ask_albert("خودت رو در یک جمله کوتاه معرفی کن.")
        ok = send(OWNER, "✅ Camo AI زنده شد (تست خودکار)\n\n" + reply.strip()[:1500])
        log("self test sent:", ok)
    except Exception as e:
        log("self test error:", e)
        send(OWNER, "❌ Camo AI تست خودکار شکست خورد: " + str(e)[:200])

def main():
    if os.environ.get("SELF_TEST") == "1":
        self_test()
        return
    off = load_offset()
    if off is None:
        # Bootstrap: drain backlog WITHOUT replying (avoid replaying old messages)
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
                off = handle(u, off)
            except Exception as e:
                log("handle error:", e)
        time.sleep(1)
    save_offset(off)
    log("window done, offset =", off)

if __name__ == "__main__":
    main()

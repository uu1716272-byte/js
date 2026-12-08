import os
import random
import threading
import time
from io import BytesIO
from urllib.parse import quote
from flask import Flask
import requests

# বটের মূল কনফিগারেশন
BOT_NAME = "Noor bot"
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
TEXT_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
PORT = int(os.environ.get("PORT", 10000))

app = Flask(__name__)
http = requests.Session()
chat_histories = {}


@app.route("/")
def home():
    """Render হেলথ চেকের জন্য রুট এন্ডপয়েন্ট।"""
    return f"{BOT_NAME} is alive and running!", 200


def run_web_server():
    """ব্যাকগ্রাউন্ডে Flask ওয়েব সার্ভার চালায়।"""
    app.run(host="0.0.0.0", port=PORT, use_reloader=False)


def send_chat_action(chat_id: int, action: str = "typing"):
    """টেলিগ্রামে typing / upload_photo / record_voice ইন্ডিকেটর পাঠায়।"""
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendChatAction"
    try:
        http.post(url, json={"chat_id": chat_id, "action": action}, timeout=5)
    except Exception:
        pass


def send_telegram_message(chat_id: int, text: str):
    """টেলিগ্রামে টেক্সট মেসেজ পাঠায়।"""
    safe_text = text[:4000] + "..." if len(text) > 4000 else text
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    try:
        http.post(
            url,
            json={"chat_id": chat_id, "text": safe_text},
            timeout=(5, 15),
        )
    except Exception as e:
        print("sendMessage error:", e, flush=True)


def send_telegram_photo(chat_id: int, image_bytes: bytes, caption: str = ""):
    """টেলিগ্রামে জেনারেট করা ছবি পাঠায়।"""
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto"
    try:
        files = {"photo": ("noor_bot_image.png", BytesIO(image_bytes), "image/png")}
        data = {"chat_id": str(chat_id)}
        if caption:
            data["caption"] = caption[:1000]
        res = http.post(url, data=data, files=files, timeout=(5, 35))
        if res.status_code != 200:
            print("sendPhoto failed:", res.text[:250], flush=True)
            send_telegram_message(chat_id, "ছবি পাঠাতে সাময়িক সমস্যা হয়েছে।")
    except Exception as e:
        print("sendPhoto error:", e, flush=True)
        send_telegram_message(chat_id, "ছবি পাঠাতে সমস্যা হয়েছে।")


def send_telegram_audio(chat_id: int, audio_bytes: bytes, title: str = "Noor Bot Audio", caption: str = ""):
    """টেলিগ্রামে জেনারেট করা অডিও/ভয়েস ফাইল পাঠায়।"""
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendAudio"
    try:
        files = {"audio": ("noor_bot_audio.mp3", BytesIO(audio_bytes), "audio/mpeg")}
        data = {"chat_id": str(chat_id), "title": title[:64]}
        if caption:
            data["caption"] = caption[:1000]
        res = http.post(url, data=data, files=files, timeout=(5, 35))
        if res.status_code != 200:
            print("sendAudio failed:", res.text[:250], flush=True)
            send_telegram_message(chat_id, "অডিও পাঠাতে সাময়িক সমস্যা হয়েছে।")
    except Exception as e:
        print("sendAudio error:", e, flush=True)
        send_telegram_message(chat_id, "অডিও পাঠাতে সমস্যা হয়েছে।")


def generate_image_pollinations(prompt: str):
    """
    কোনো API Key ছাড়াই Pollinations.ai দিয়ে ফ্রি ছবি তৈরি করে বাইটস রিটার্ন করে।
    """
    try:
        encoded_prompt = quote(prompt, safe="")
        seed = random.randint(1, 999999)
        url = (
            f"https://image.pollinations.ai/prompt/{encoded_prompt}"
            f"?width=1024&height=1024&seed={seed}&nologo=true"
        )
        res = http.get(url, timeout=(10, 45))
        if res.status_code == 200 and res.content:
            return res.content
        print("Pollinations image error:", res.status_code, flush=True)
    except Exception as e:
        print("Pollinations image exception:", e, flush=True)
    return None


def generate_audio_pollinations(prompt: str, voice: str = "alloy"):
    """
    কোনো API Key ছাড়াই Pollinations.ai দিয়ে ফ্রি অডিও/ভয়েস তৈরি করে বাইটস রিটার্ন করে।
    """
    try:
        encoded_prompt = quote(prompt, safe="")
        url = (
            f"https://text.pollinations.ai/{encoded_prompt}"
            f"?model=openai-audio&voice={voice}"
        )
        res = http.get(url, timeout=(10, 45))
        content_type = res.headers.get("Content-Type", "")
        if res.status_code == 200 and res.content and "audio" in content_type:
            return res.content
        print("Pollinations audio error:", res.status_code, content_type, flush=True)
    except Exception as e:
        print("Pollinations audio exception:", e, flush=True)
    return None


def ask_gemini_with_history(chat_id: int, user_text: str) -> str:
    """সাধারণ টেক্সট চ্যাটের জন্য Gemini API ব্যবহার করে।"""
    history = chat_histories.setdefault(chat_id, [])
    history.append({"role": "user", "parts": [{"text": user_text}]})
    recent_history = history[-6:]

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{TEXT_MODEL}:generateContent?key={GEMINI_API_KEY}"
    )
    payload = {
        "contents": recent_history,
        "generationConfig": {
            "maxOutputTokens": 600,
            "temperature": 0.7,
        },
    }

    try:
        res = http.post(url, json=payload, timeout=(5, 20))
        data = res.json()

        if res.status_code != 200:
            history.pop()
            err_msg = data.get("error", {}).get("message", "Unknown error")
            return f"Gemini API Error: {err_msg}"

        candidates = data.get("candidates", [])
        if not candidates:
            history.pop()
            return "দুঃখিত, কোনো উত্তর তৈরি করা যায়নি।"

        parts = candidates[0].get("content", {}).get("parts", [])
        reply_text = "".join(p.get("text", "") for p in parts).strip()

        if not reply_text:
            history.pop()
            return "দুঃখিত, কোনো উত্তর তৈরি করা যায়নি।"

        history.append({"role": "model", "parts": [{"text": reply_text}]})
        return reply_text
    except Exception as e:
        if history and history[-1].get("role") == "user":
            history.pop()
        return f"কানেকশন এরর: {e}"


def handle_text_message(chat_id: int, text: str):
    """ইউজারের কমান্ড ও মেসেজ অনুযায়ী সঠিক ফাংশন চালায়।"""
    clean_text = text.strip()

    if clean_text == "/start":
        send_telegram_message(
            chat_id,
            f"স্বাগতম! আমি {BOT_NAME}।\n"
            "• যেকোনো প্রশ্ন লিখুন (Gemini AI উত্তর দেবে)\n"
            "• /img <প্রম্পট> — আনলিমিটেড ফ্রি ফটো তৈরি\n"
            "• /voice <প্রম্পট> — ফ্রি ভয়েস বা অডিও তৈরি\n"
            "• /clear — চ্যাট হিস্টোরি মুছুন",
        )
        return

    if clean_text == "/clear":
        chat_histories[chat_id] = []
        send_telegram_message(chat_id, "আপনার আগের চ্যাট হিস্টোরি মুছে ফেলা হয়েছে।")
        return

    # ফ্রি ফটো জেনারেশন (/img)
    if clean_text.startswith("/img"):
        prompt = clean_text[4:].strip()
        if not prompt:
            send_telegram_message(chat_id, "ব্যবহার: /img A futuristic city at sunset")
            return

        send_chat_action(chat_id, "upload_photo")
        img_bytes = generate_image_pollinations(prompt)
        if img_bytes:
            send_telegram_photo(chat_id, img_bytes, caption=f"🎨 {prompt}")
        else:
            send_telegram_message(chat_id, "দুঃখিত, এই মুহূর্তে ফটো তৈরি করা যায়নি। একটু পর আবার চেষ্টা করুন।")
        return

    # ফ্রি ভয়েস/অডিও জেনারেশন (/voice বা /audio)
    if clean_text.startswith("/voice") or clean_text.startswith("/audio"):
        cmd_len = 6
        prompt = clean_text[cmd_len:].strip()
        if not prompt:
            send_telegram_message(chat_id, "ব্যবহার: /voice Say Assalamu Alaikum warmly in Bengali")
            return

        send_chat_action(chat_id, "record_voice")
        audio_bytes = generate_audio_pollinations(prompt)
        if audio_bytes:
            send_telegram_audio(chat_id, audio_bytes, title=prompt, caption=f"🎧 {prompt}")
        else:
            send_telegram_message(chat_id, "দুঃখিত, এই মুহূর্তে অডিও তৈরি করা যায়নি। একটু পর আবার চেষ্টা করুন।")
        return

    # সাধারণ টেক্সট চ্যাট (Gemini API)
    send_chat_action(chat_id, "typing")
    reply = ask_gemini_with_history(chat_id, clean_text)
    send_telegram_message(chat_id, reply)


def poll_telegram():
    """টেলিগ্রাম থেকে নতুন মেসেজ পোল করে থ্রেডে পাঠায়।"""
    offset = None
    while True:
        try:
            params = {"timeout": 15}
            if offset is not None:
                params["offset"] = offset

            res = http.get(
                f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates",
                params=params,
                timeout=(5, 25),
            )
            data = res.json()

            if data.get("ok"):
                for update in data.get("result", []):
                    offset = update["update_id"] + 1
                    msg = update.get("message") or update.get("edited_message")
                    if not msg or not msg.get("text"):
                        continue

                    chat_id = msg["chat"]["id"]
                    threading.Thread(
                        target=handle_text_message,
                        args=(chat_id, msg["text"]),
                        daemon=True,
                    ).start()
        except Exception as e:
            print("Polling error:", e, flush=True)
            time.sleep(2)


if __name__ == "__main__":
    if not BOT_TOKEN or not GEMINI_API_KEY:
        raise ValueError(
            "BOT_TOKEN এবং GEMINI_API_KEY অবশ্যই Render Environment Variables-এ সেট করতে হবে।"
        )

    print(f"Starting {BOT_NAME} (Chat={TEXT_MODEL}, Media=Pollinations) on port {PORT}...", flush=True)
    threading.Thread(target=run_web_server, daemon=True).start()
    poll_telegram()
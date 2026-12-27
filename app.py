import os
import logging
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("rknadmin")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = os.getenv("ADMIN_ID", "").strip()
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()
API = f"https://api.telegram.org/bot{BOT_TOKEN}" if BOT_TOKEN else ""
# In-memory mapping is suitable only for the first demo. Use Redis/Postgres for persistence.
REPLY_MAP = {}

def telegram(method, payload):
    if not API:
        raise RuntimeError("BOT_TOKEN is not configured")
    response = requests.post(f"{API}/{method}", json=payload, timeout=25)
    response.raise_for_status()
    data = response.json()
    if not data.get("ok"):
        raise RuntimeError(data.get("description", "Telegram API error"))
    return data["result"]

@app.get("/")
def home():
    return "RKN Admin bot service is running", 200

@app.get("/health")
def health():
    return jsonify(status="ok", configured=bool(BOT_TOKEN and ADMIN_ID)), 200

@app.post("/webhook")
def webhook():
    if WEBHOOK_SECRET:
        supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if supplied != WEBHOOK_SECRET:
            return jsonify(error="unauthorized"), 403

    update = request.get_json(silent=True) or {}
    message = update.get("message") or update.get("edited_message")
    if not message:
        return jsonify(ok=True)

    chat = message.get("chat", {})
    chat_id = chat.get("id")
    text = message.get("text", "")

    # Admin replies to a message copied into the admin's private chat.
    if str(chat_id) == ADMIN_ID:
        reply = message.get("reply_to_message")
        if reply:
            target_chat = REPLY_MAP.get(str(reply.get("message_id")))
            if target_chat:
                try:
                    telegram("copyMessage", {
                        "chat_id": target_chat,
                        "from_chat_id": chat_id,
                        "message_id": message["message_id"]
                    })
                except Exception:
                    log.exception("Could not deliver admin reply")
        return jsonify(ok=True)

    # Ignore groups/channels and messages from bots.
    if chat.get("type") != "private" or message.get("from", {}).get("is_bot"):
        return jsonify(ok=True)

    # Don't forward commands other than /start as regular support messages.
    if text.startswith("/start"):
        first_name = message.get("from", {}).get("first_name", "there")
        telegram("sendMessage", {
            "chat_id": chat_id,
            "text": f"Hi {first_name}! Send your message here. Our admin will reply to you."
        })
        return jsonify(ok=True)

    try:
        copied = telegram("copyMessage", {
            "chat_id": int(ADMIN_ID),
            "from_chat_id": chat_id,
            "message_id": message["message_id"]
        })
        admin_message_id = copied["message_id"]
        REPLY_MAP[str(admin_message_id)] = chat_id
        # Add a small identifying header as a separate admin message.
        user = message.get("from", {})
        label = user.get("username")
        identity = f"@{label}" if label else f"{user.get('first_name', 'User')} (ID: {chat_id})"
        telegram("sendMessage", {
            "chat_id": int(ADMIN_ID),
            "text": f"Message from {identity}\nReply directly to the copied message above."
        })
    except Exception:
        log.exception("Could not forward user message")
    return jsonify(ok=True)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "10000")))

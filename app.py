import os
import logging
import html
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("rknadmin")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
# Set ADMIN_IDS to comma-separated Telegram user IDs. ADMIN_ID remains supported
# as a fallback for deployments that still use the original single-admin setting.
_raw_admin_ids = os.getenv("ADMIN_IDS", os.getenv("ADMIN_ID", ""))
ADMIN_IDS = {
    value.strip()
    for value in _raw_admin_ids.split(",")
    if value.strip()
}
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()
API = f"https://api.telegram.org/bot{BOT_TOKEN}" if BOT_TOKEN else ""
# In-memory mapping is suitable only for the first demo. Use Redis/Postgres for persistence.
# Each copied message ID maps to the original user's chat ID, for replies from either admin.
REPLY_MAP = {}
COMMANDS_REGISTERED = False
REGISTERED_ADMIN_MENUS = set()

USER_COMMANDS = [
    {"command": "start", "description": "Start the support bot"}
]
ADMIN_COMMANDS = USER_COMMANDS + [
    {"command": "help", "description": "Show admin commands"},
    {"command": "stats", "description": "View bot statistics"},
    {"command": "broadcast", "description": "Broadcast a message to users"},
    {"command": "ban", "description": "Block a user"},
    {"command": "unban", "description": "Unblock a user"},
]


def register_command_menus():
    """Show /start to users and admin commands in each available admin chat."""
    global COMMANDS_REGISTERED
    if not BOT_TOKEN:
        return

    if not COMMANDS_REGISTERED:
        try:
            telegram("setMyCommands", {"commands": USER_COMMANDS})
            COMMANDS_REGISTERED = True
            log.info("Registered the public /start command menu")
        except Exception as exc:
            log.error("Could not register public command menu: %s", exc)
            return

    for admin_id in ADMIN_IDS - REGISTERED_ADMIN_MENUS:
        try:
            telegram("setMyCommands", {
                "commands": ADMIN_COMMANDS,
                "scope": {"type": "chat", "chat_id": int(admin_id)}
            })
            REGISTERED_ADMIN_MENUS.add(admin_id)
            log.info("Registered admin command menu for admin %s", admin_id)
        except Exception as exc:
            log.error(
                "Could not register command menu for admin %s: %s. "
                "Ask that admin to open the bot and press /start, then retry.",
                admin_id, exc
            )


def telegram(method, payload):
    if not API:
        raise RuntimeError("BOT_TOKEN is not configured")
    response = requests.post(f"{API}/{method}", json=payload, timeout=25)
    try:
        data = response.json()
    except ValueError:
        response.raise_for_status()
        raise RuntimeError("Telegram returned a non-JSON response")
    if not response.ok or not data.get("ok"):
        description = data.get("description", f"Telegram HTTP {response.status_code}")
        raise RuntimeError(f"{description} (HTTP {response.status_code})")
    return data["result"]


@app.get("/")
def home():
    return "RKN Admin bot service is running", 200


@app.get("/health")
def health():
    return jsonify(status="ok", configured=bool(BOT_TOKEN and ADMIN_IDS),
                   admin_count=len(ADMIN_IDS)), 200


@app.get("/bot-status")
def bot_status():
    """Check the configured token with Telegram without exposing the token."""
    if not BOT_TOKEN:
        return jsonify(ok=False, error="BOT_TOKEN is not configured"), 503
    try:
        response = requests.get(f"{API}/getMe", timeout=15)
        try:
            data = response.json()
        except ValueError:
            return jsonify(ok=False, http_status=response.status_code,
                           error="Telegram returned a non-JSON response"), 502

        if response.ok and data.get("ok"):
            result = data.get("result", {})
            return jsonify(ok=True, bot_username=result.get("username"),
                           bot_id=result.get("id")), 200

        log.error("Telegram getMe failed: HTTP %s; %s",
                  response.status_code, data.get("description", "Unknown error"))
        return jsonify(ok=False, http_status=response.status_code,
                       error_code=data.get("error_code"),
                       description=data.get("description", "Telegram API error")), 502
    except requests.RequestException:
        log.exception("Telegram getMe request failed")
        return jsonify(ok=False, error="Could not reach Telegram API"), 502


@app.post("/webhook")
def webhook():
    register_command_menus()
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
    chat_id_text = str(chat_id)
    text = message.get("text", "")

    # Either configured admin can reply to the copied user message.
    if chat_id_text in ADMIN_IDS:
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

    if not ADMIN_IDS:
        log.error("No admin IDs configured; cannot forward user message")
        return jsonify(ok=True)

    # Handle /start without forwarding it as a support message.
    if text.startswith("/start"):
        telegram("sendMessage", {
            "chat_id": chat_id,
            "text": (
                "<b>👋 Hi! Send your message here. Our bot admin will reply to you.</b>\\n\\n"
                "<b>👋 ನಮಸ್ಕಾರ! ನಿಮ್ಮ ಸಂದೇಶವನ್ನು ಇಲ್ಲಿ ಬಾಟ್‌ಗೆ ಕಳುಹಿಸಿ. ನಮ್ಮ ಅಡ್ಮಿನ್ ನಿಮಗೆ ಉತ್ತರ ಕೊಡುತ್ತಾರೆ.</b>"
            ),
            "parse_mode": "HTML",
            "reply_markup": {
                "inline_keyboard": [[
                    {"text": "📢 Main Channel", "url": "https://t.me/rkn_update", "style": "primary"}
                ]]
            }
        })
        return jsonify(ok=True)

    user = message.get("from", {})
    username = user.get("username")
    full_name = " ".join(part for part in [user.get("first_name"), user.get("last_name")] if part).strip() or "User"
    identity_parts = [html.escape(full_name), f"ID: {chat_id}"]
    if username:
        identity_parts.insert(0, f"@{html.escape(username)}")
    identity = " | ".join(identity_parts)

    for admin_id in ADMIN_IDS:
        try:
            copied = telegram("copyMessage", {
                "chat_id": int(admin_id),
                "from_chat_id": chat_id,
                "message_id": message["message_id"]
            })
            REPLY_MAP[str(copied["message_id"])] = chat_id
            telegram("sendMessage", {
                "chat_id": int(admin_id),
                "text": f"<b>Message from {identity}</b>\\nReply directly to the copied message above.",
                "parse_mode": "HTML"
            })
        except Exception:
            log.exception("Could not forward user message to admin %s", admin_id)

    return jsonify(ok=True)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "10000")))

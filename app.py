import os
import json
import requests
from flask import (
    Flask, request, redirect, url_for,
    render_template, flash
)
from werkzeug.utils import secure_filename


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
CHANNELS_FILE = os.path.join(BASE_DIR, "channels.json")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get(
    "SECRET_KEY",
    "change-this-secret-key"
)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024


# ---------- storage helpers ----------

def load_json(path, default):
    if not os.path.exists(path):
        return default

    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def get_config():
    return load_json(CONFIG_FILE, {"bot_token": ""})


def save_config(cfg):
    save_json(CONFIG_FILE, cfg)


def get_channels():
    return load_json(CHANNELS_FILE, [])


def save_channels(channels):
    save_json(CHANNELS_FILE, channels)


def get_bot_token():
    return os.environ.get("BOT_TOKEN") or get_config().get("bot_token", "")


def allowed_file(filename):
    return "." in filename and \
        filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


# ---------- telegram helpers ----------

def telegram_api_url(method):
    token = get_bot_token()
    return f"https://api.telegram.org/bot{token}/{method}"


def build_reply_markup(buttons):
    if not buttons:
        return None
    return {"inline_keyboard": buttons}


def send_message(chat_id, text, parse_mode, buttons):
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": False,
    }

    markup = build_reply_markup(buttons)

    if markup:
        payload["reply_markup"] = json.dumps(markup)

    resp = requests.post(
        telegram_api_url("sendMessage"),
        data=payload,
        timeout=30
    )

    return resp.json()


def send_photo(chat_id, photo_path, caption, parse_mode, buttons):
    markup = build_reply_markup(buttons)

    data = {
        "chat_id": chat_id,
        "caption": caption,
        "parse_mode": parse_mode,
    }

    if markup:
        data["reply_markup"] = json.dumps(markup)

    with open(photo_path, "rb") as f:
        files = {"photo": f}

        resp = requests.post(
            telegram_api_url("sendPhoto"),
            data=data,
            files=files,
            timeout=60
        )

    return resp.json()


def telegram_get_me():
    try:
        resp = requests.get(
            telegram_api_url("getMe"),
            timeout=15
        )
        return resp.json()
    except requests.RequestException as e:
        return {"ok": False, "description": str(e)}


# ---------- automatic telegram channel detection ----------

def setup_webhook():
    """
    Automatically tells Telegram where to send bot updates.
    """

    token = get_bot_token()

    if not token:
        return

    # Example:
    # https://yourdomain.com/telegram/webhook
    webhook_url = request.url_root.rstrip("/") + "/telegram/webhook"

    try:
        requests.post(
            telegram_api_url("setWebhook"),
            json={
                "url": webhook_url,
                "allowed_updates": ["my_chat_member"]
            },
            timeout=15
        )
    except requests.RequestException:
        pass


def add_detected_chat(chat):
    """
    Automatically adds a Telegram group/channel
    when the bot gets the required permission.
    """

    chat_id = chat.get("id")
    chat_type = chat.get("type")

    # Only groups, supergroups and channels
    if chat_type not in ("group", "supergroup", "channel"):
        return

    bot_info = telegram_get_me()

    if not bot_info.get("ok"):
        return

    bot_id = bot_info["result"]["id"]

    # Check bot's membership/permission
    try:
        resp = requests.get(
            telegram_api_url("getChatMember"),
            params={
                "chat_id": chat_id,
                "user_id": bot_id
            },
            timeout=15
        )

        result = resp.json()

    except requests.RequestException:
        return

    if not result.get("ok"):
        return

    member = result.get("result", {})
    status = member.get("status")

    # We only auto-register when bot is admin/creator.
    if status not in ("administrator", "creator"):
        return

    # For channels, make sure bot can actually post.
    if chat_type == "channel":
        if status == "administrator":
            if member.get("can_post_messages") is False:
                return

    name = (
        chat.get("title")
        or chat.get("username")
        or str(chat_id)
    )

    username = chat.get("username", "")

    channels = get_channels()

    # Prevent duplicates
    for channel in channels:
        if str(channel.get("chat_id")) == str(chat_id):

            # Update information if it changed
            channel["name"] = name
            channel["type"] = chat_type
            channel["username"] = username

            save_channels(channels)
            return

    # Add new chat
    channels.append({
        "name": name,
        "chat_id": str(chat_id),
        "type": chat_type,
        "username": username
    })

    save_channels(channels)

    print(
        f"Automatically added Telegram chat: "
        f"{name} ({chat_id})"
    )


def remove_detected_chat(chat_id):
    """
    Remove a group/channel when the bot leaves
    or gets removed.
    """

    channels = get_channels()

    new_channels = [
        c for c in channels
        if str(c.get("chat_id")) != str(chat_id)
    ]

    if len(new_channels) != len(channels):
        save_channels(new_channels)

        print(
            f"Automatically removed Telegram chat: {chat_id}"
        )


@app.route("/telegram/webhook", methods=["POST"])
def telegram_webhook():
    """
    Telegram sends membership changes here.
    """

    update = request.get_json(silent=True)

    if not update:
        return "OK"

    membership = update.get("my_chat_member")

    if membership:

        chat = membership.get("chat", {})

        new_member = membership.get(
            "new_chat_member",
            {}
        )

        new_status = new_member.get("status")

        chat_id = chat.get("id")

        if new_status in (
            "administrator",
            "creator"
        ):
            add_detected_chat(chat)

        elif new_status in (
            "left",
            "kicked"
        ):
            if chat_id:
                remove_detected_chat(chat_id)

    return "OK"


# ---------- routes ----------

@app.route("/", methods=["GET"])
def index():
    channels = get_channels()
    token_set = bool(get_bot_token())

    return render_template(
        "index.html",
        channels=channels,
        token_set=token_set
    )


@app.route("/publish", methods=["POST"])
def publish():

    channels = get_channels()
    token = get_bot_token()

    if not token:
        flash(
            "No bot token configured. Go to Settings first.",
            "error"
        )
        return redirect(url_for("index"))

    chat_id = request.form.get("chat_id")
    text = request.form.get("text", "").strip()
    parse_mode = request.form.get("parse_mode", "HTML")
    buttons_json = request.form.get("buttons_json", "[]")

    if not chat_id:
        flash(
            "Please select a channel/group to post to.",
            "error"
        )
        return redirect(url_for("index"))

    if not text:
        flash(
            "Message text cannot be empty.",
            "error"
        )
        return redirect(url_for("index"))

    try:
        buttons = json.loads(buttons_json) if buttons_json else []
    except json.JSONDecodeError:
        buttons = []

    image = request.files.get("image")
    saved_image_path = None

    try:

        if image and image.filename and allowed_file(image.filename):

            filename = secure_filename(image.filename)

            saved_image_path = os.path.join(
                app.config["UPLOAD_FOLDER"],
                filename
            )

            image.save(saved_image_path)

            result = send_photo(
                chat_id,
                saved_image_path,
                text,
                parse_mode,
                buttons
            )

        else:

            result = send_message(
                chat_id,
                text,
                parse_mode,
                buttons
            )

    finally:

        if saved_image_path and os.path.exists(saved_image_path):
            os.remove(saved_image_path)

    if result.get("ok"):
        flash(
            "Message published to Telegram successfully!",
            "success"
        )
    else:
        flash(
            f"Telegram API error: "
            f"{result.get('description', 'unknown error')}",
            "error"
        )

    return redirect(url_for("index"))


@app.route("/settings", methods=["GET", "POST"])
def settings():

    if request.method == "POST":

        action = request.form.get("action")

        if action == "save_token":

            token = request.form.get(
                "bot_token",
                ""
            ).strip()

            cfg = get_config()

            cfg["bot_token"] = token

            save_config(cfg)

            flash(
                "Bot token saved.",
                "success"
            )

            return redirect(url_for("settings"))

        elif action == "delete_channel":

            index_to_remove = request.form.get("index")

            channels = get_channels()

            try:

                idx = int(index_to_remove)

                removed = channels.pop(idx)

                save_channels(channels)

                flash(
                    f"Channel '{removed['name']}' removed.",
                    "success"
                )

            except (ValueError, IndexError):

                flash(
                    "Could not remove that channel.",
                    "error"
                )

        return redirect(url_for("settings"))

    cfg = get_config()

    channels = get_channels()

    bot_info = None

    if get_bot_token():

        bot_info = telegram_get_me()

        # Configure Telegram webhook automatically
        # whenever the Settings page is opened.
        if bot_info.get("ok"):
            setup_webhook()

    return render_template(
        "settings.html",
        bot_token=cfg.get("bot_token", ""),
        env_token_active=bool(
            os.environ.get("BOT_TOKEN")
        ),
        channels=channels,
        bot_info=bot_info
    )


if __name__ == "__main__":
    app.run(
        debug=True,
        host="0.0.0.0",
        port=5000
    )

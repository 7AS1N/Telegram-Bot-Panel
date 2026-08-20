import os
import json
from functools import wraps
import requests
from flask import (
    Flask, request, redirect, url_for,
    render_template, flash, session
)
from werkzeug.utils import secure_filename

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
CHANNELS_FILE = os.path.join(BASE_DIR, "channels.json")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024  # 20 MB

# ---------- auth helpers & decorator ----------

def get_auth_credentials():
    username = os.environ.get("ADMIN_USERNAME", "admin")
    password = os.environ.get("ADMIN_PASSWORD", "admin123")
    return username, password

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login", next=request.url))
        return f(*args, **kwargs)
    return decorated_function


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
    resp = requests.post(telegram_api_url("sendMessage"), data=payload, timeout=30)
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
        resp = requests.post(telegram_api_url("sendPhoto"), data=data, files=files, timeout=60)
    return resp.json()


def telegram_get_me():
    try:
        resp = requests.get(telegram_api_url("getMe"), timeout=15)
        return resp.json()
    except requests.RequestException as e:
        return {"ok": False, "description": str(e)}


# ---------- routes ----------

@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("logged_in"):
        return redirect(url_for("index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        admin_user, admin_pass = get_auth_credentials()

        if username == admin_user and password == admin_pass:
            session["logged_in"] = True
            flash("Logged in successfully.", "success")
            next_page = request.args.get("next")
            return redirect(next_page or url_for("index"))
        else:
            flash("Invalid username or password.", "error")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.pop("logged_in", None)
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


@app.route("/", methods=["GET"])
@login_required
def index():
    channels = get_channels()
    token_set = bool(get_bot_token())
    return render_template("index.html", channels=channels, token_set=token_set)


@app.route("/publish", methods=["POST"])
@login_required
def publish():
    channels = get_channels()
    token = get_bot_token()

    if not token:
        flash("No bot token configured. Go to Settings first.", "error")
        return redirect(url_for("index"))

    chat_id = request.form.get("chat_id")
    text = request.form.get("text", "").strip()
    parse_mode = request.form.get("parse_mode", "HTML")
    buttons_json = request.form.get("buttons_json", "[]")

    if not chat_id:
        flash("Please select a channel/group to post to.", "error")
        return redirect(url_for("index"))

    if not text:
        flash("Message text cannot be empty.", "error")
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
            saved_image_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
            image.save(saved_image_path)
            result = send_photo(chat_id, saved_image_path, text, parse_mode, buttons)
        else:
            result = send_message(chat_id, text, parse_mode, buttons)
    finally:
        if saved_image_path and os.path.exists(saved_image_path):
            os.remove(saved_image_path)

    if result.get("ok"):
        flash("Message published to Telegram successfully!", "success")
    else:
        flash(f"Telegram API error: {result.get('description', 'unknown error')}", "error")

    return redirect(url_for("index"))


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    if request.method == "POST":
        action = request.form.get("action")

        if action == "save_token":
            token = request.form.get("bot_token", "").strip()
            cfg = get_config()
            cfg["bot_token"] = token
            save_config(cfg)
            flash("Bot token saved.", "success")

        elif action == "add_channel":
            name = request.form.get("channel_name", "").strip()
            chat_id = request.form.get("channel_id", "").strip()
            if name and chat_id:
                channels = get_channels()
                channels.append({"name": name, "chat_id": chat_id})
                save_channels(channels)
                flash(f"Channel '{name}' added.", "success")
            else:
                flash("Channel name and chat ID are both required.", "error")

        elif action == "delete_channel":
            index_to_remove = request.form.get("index")
            channels = get_channels()
            try:
                idx = int(index_to_remove)
                removed = channels.pop(idx)
                save_channels(channels)
                flash(f"Channel '{removed['name']}' removed.", "success")
            except (ValueError, IndexError):
                flash("Could not remove that channel.", "error")

        return redirect(url_for("settings"))

    cfg = get_config()
    channels = get_channels()
    bot_info = None
    if get_bot_token():
        bot_info = telegram_get_me()
    return render_template(
        "settings.html",
        bot_token=cfg.get("bot_token", ""),
        env_token_active=bool(os.environ.get("BOT_TOKEN")),
        channels=channels,
        bot_info=bot_info,
    )


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)

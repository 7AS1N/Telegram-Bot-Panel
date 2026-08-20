# Telegram Publisher (cPanel Python App)

A tiny Flask web app you run on cPanel's "Setup Python App" tool. It lets you:

- Set your Telegram bot token from a web page (or via an environment variable)
- Add channels/groups to a dropdown list
- Compose a message with text formatting (HTML or Markdown), an optional image,
  and optional inline buttons (text + link)
- Publish the post straight to the selected Telegram channel/group

## 1. Upload the files

Upload the whole `telegram_bot` folder to your server (e.g. via File Manager
or FTP). Note the path — you'll need it for "Application root" below. It does
**not** need to be inside `public_html`.

## 2. Create the Python App in cPanel

In **Tools → Setup Python App → Create Application** (the screen in your
screenshot):

| Field | Value |
|---|---|
| Python version | 3.8+ (3.6 works but a newer version is recommended) |
| Application root | the folder you uploaded to, e.g. `telegram_bot` |
| Application URL | pick the domain/subdomain, e.g. `bot.yourdomain.com` |
| Application startup file | `passenger_wsgi.py` |
| Application entry point | `application` |

Click **Create**.

## 3. Install dependencies

After creation, cPanel shows a command like:

```
source /home/USER/virtualenv/telegram_bot/3.11/bin/activate && cd /home/USER/telegram_bot
```

Run that, then:

```
pip install -r requirements.txt
```

Or use the "Run Pip Install" button on the app page and point it at
`requirements.txt`.

## 4. Set the bot token and webhook URL as environment variables

In the same **Python App** page, under **Environment variables**, click **Add variable** and add the following variables:

### `BOT_TOKEN`

* **Name:** `BOT_TOKEN`
* **Value:** The token you received from [@BotFather](https://t.me/BotFather)

### `WEBHOOK_BASE_URL`

* **Name:** `WEBHOOK_BASE_URL`
* **Value:** Your public HTTPS domain, for example:

```text
https://yourdomain.com
```

The application will use this URL to automatically configure the Telegram webhook. Make sure the URL uses **HTTPS** and points to your domain where the Python application is running.

For example:

```text
BOT_TOKEN=123456789:AAxxxxxxxxxxxxxxxxxxxx
WEBHOOK_BASE_URL=https://yourdomain.com
```

Using environment variables is the recommended and more secure option because sensitive configuration such as the bot token is kept outside the application code.

After adding or changing the environment variables, click **Restart** on the Python App page so the application loads the new values.

> **Important:** Do not add `/webhook` to `WEBHOOK_BASE_URL` unless your application specifically requires it. The application will handle the webhook endpoint automatically.


## 5. Open the app

Visit the Application URL you chose (e.g. `https://bot.yourdomain.com`).

- Go to **Settings** → paste your bot token (if you didn't use the env
  variable) → **Save token**.
- Add your channel(s)/group(s): give the bot admin rights in that Telegram
  channel/group first, then add its chat ID here. For public channels you
  can use `@yourchannelname`; for private channels/groups use the numeric
  ID (e.g. `-1001234567890` — you can get this by forwarding a message from
  the channel to [@userinfobot](https://t.me/userinfobot), or checking
  `https://api.telegram.org/bot<token>/getUpdates` after posting in the
  group).
- Go back to **Compose**, pick the channel from the dropdown, write your
  text, optionally attach an image and add buttons, then **Publish to
  Telegram**.

## Notes

- Formatting: choose HTML (recommended) and use tags like `<b>bold</b>`,
  `<i>italic</i>`, `<a href="https://...">link</a>`; or choose Markdown and
  use `*bold*`, `_italic_`, `[link](https://...)`.
- Buttons: each row you add becomes one inline button under the post,
  linking to the URL you give it.
- If you ever get "Forbidden: bot is not a member of the channel chat",
  add the bot as an admin of that channel/group first.
- Whenever you edit `app.py` or install new packages, click **Restart** on
  the cPanel Python App page.

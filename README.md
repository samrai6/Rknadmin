# RKN Admin

A Telegram support inbox MVP: users message your bot, both configured admins receive a copy in private chat, and either admin can reply using Telegram's Reply action.

## Deploy on Render

- Create a Web Service from this repository.
- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app`
- Add environment variables:
  - `BOT_TOKEN`: your Telegram bot token.
  - `ADMIN_IDS`: comma-separated Telegram user IDs for all admins.
  - `WEBHOOK_SECRET`: a long random secret used to verify webhook requests.

For the current two-admin setup, set `ADMIN_IDS` to:

`1315244338,7508245094`

After deployment, set the webhook (replace placeholders):

`https://api.telegram.org/bot<BOT_TOKEN>/setWebhook?url=https://YOUR-SERVICE.onrender.com/webhook&secret_token=<WEBHOOK_SECRET>`

Check it with `https://api.telegram.org/bot<BOT_TOKEN>/getWebhookInfo`.

## MVP limitations

- One connected bot; both configured admins can receive and reply to support messages.
- Reply routing is currently in memory and is lost on restart/redeploy. Add Redis or PostgreSQL before production.
- This service owns the bot webhook; the same bot webhook cannot be active in another app at the same time.
- A user must start the bot before it can send them messages.
- Keep tokens and secrets in Render environment variables, never in GitHub.

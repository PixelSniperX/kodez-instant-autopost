# KODEZ Instant AutoPost Button Bot
**Build. Automate. Scale.**

Send the bot a photo with a link in the caption and it publishes the photo to your Telegram
channel **immediately**, with two inline buttons: `[ බලන්න ] [ Download ]`, both opening your link.
The admin's caption and the link text are never shown in the channel post.

There is no scheduling, no posting queue and no delayed publishing. Every valid photo is
published the moment it is received, and the admin is told "Published" only after Telegram
confirms it.

## Features
- Admin-only control (Telegram user IDs in `.env`, mirrored in SQLite)
- First valid `http://` / `https://` link in the caption is used (visible links and hidden text-links)
- Multiple links: the first valid one is used and the admin is told
- Rejects: missing caption, no valid link, text/other message types, albums, stale messages
- Duplicate protection: processed Telegram update IDs are stored in SQLite
- Public channels: reply contains the post link. Private channels: posting works, but no public link exists (a members-only link is shown instead)
- `/start /help /status /setchannel /test /stats /cancel`
- SQLite statistics: successes, failures, timestamps, message IDs, error log

## Requirements
Ubuntu 22.04/24.04 VPS, Python 3.12+, outbound HTTPS access to `api.telegram.org`.
Memory use is small (the service is capped at 300 MB in the unit file).

## 1. Create the bot and the channel permissions
1. In Telegram open **@BotFather** → `/newbot` → copy the **token**.
2. Get your numeric user ID from **@userinfobot**.
3. Open your channel → **Administrators** → **Add administrator** → pick your bot →
   enable **Post messages** (everything else can stay off) → Save.

## 2. Install on the VPS
```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip unzip
# Ubuntu 22.04 only (ships Python 3.10): use the deadsnakes PPA
#   sudo add-apt-repository ppa:deadsnakes/ppa && sudo apt install -y python3.12 python3.12-venv

# upload the ZIP (from your computer):  scp kodez-instant-autopost.zip user@YOUR_VPS:~
sudo mkdir -p /opt && sudo unzip ~/kodez-instant-autopost.zip -d /opt
cd /opt/kodez-instant-autopost
sudo chmod +x install.sh
sudo ./install.sh --service        # venv + dependencies + 'kodez' user + systemd service (enabled)
```

## 3. Configure `.env`
```bash
sudo nano /opt/kodez-instant-autopost/.env
```
Example:
```ini
BOT_TOKEN=123456789:AAExampleTokenReplaceWithYourOwnToken
ADMIN_IDS=123456789,987654321
DEFAULT_CHANNEL=@mychannel
DB_PATH=data/kodez.db
LOG_LEVEL=INFO
STALE_MESSAGE_SECONDS=600
```
`DEFAULT_CHANNEL` is optional; you can set the channel from Telegram with `/setchannel`.
`ADMIN_IDS` in `.env` is the single source of truth: removing an ID there removes that admin on restart.

## 4. Run the bot
```bash
sudo systemctl start kodez-autopost       # start
sudo systemctl stop kodez-autopost        # stop
sudo systemctl restart kodez-autopost     # restart
sudo systemctl status kodez-autopost      # status
sudo systemctl enable kodez-autopost      # start on boot (install.sh already did this)
journalctl -u kodez-autopost -f           # live logs
journalctl -u kodez-autopost -n 100 --no-pager   # last 100 lines
```
The unit uses `Restart=always`, so the bot restarts automatically after a crash or reboot.

Then, in Telegram: open your bot → `/start` → `/setchannel` (skip if `DEFAULT_CHANNEL` is set) →
`/test` → send a photo with a link in the caption.

## Using the bot
| Action | Result |
|---|---|
| Photo + caption containing `https://example.com/file` | Photo posted instantly with `බලන්න` and `Download` buttons |
| Caption with several links | First valid link used, you are told |
| Photo without caption / without valid link | Rejected, nothing published |
| Text, stickers, files, albums | Rejected with a hint |

Notes:
- Photos are re-used by Telegram file ID, so there is no extra re-compression by the bot. Photos sent as "photos" are already compressed by Telegram; images sent as "files" are not accepted.
- If a network failure happens mid-publish, the bot says delivery is **unconfirmed** and asks you to check the channel before resending, to avoid duplicates.
- Photos that reach the bot long after they were sent (for example while it was offline) are rejected, controlled by `STALE_MESSAGE_SECONDS`, so nothing is published late by surprise.
- `/test` posts a silent test message to the channel and deletes it right away.

## Update safely
```bash
cd /opt/kodez-instant-autopost
sudo systemctl stop kodez-autopost
sudo cp -a data /root/kodez-data-backup-$(date +%F)          # database backup
sudo cp -a .env /root/kodez-env-backup-$(date +%F)

# unpack the new version somewhere else, then copy code over, keeping .env, data and .venv
unzip -q ~/kodez-instant-autopost-NEW.zip -d /tmp/kodez-new
sudo rsync -a --exclude '.env' --exclude 'data' --exclude '.venv' /tmp/kodez-new/kodez-instant-autopost/ /opt/kodez-instant-autopost/

sudo ./install.sh --service        # refreshes dependencies, keeps your .env, restarts the service
journalctl -u kodez-autopost -n 50 --no-pager
```
Rollback: stop the service, restore the old code and the backups, start the service.

## Security
- Token and admin IDs live only in `.env` (mode 600, ignored by git). Nothing is hardcoded.
- Only listed admin IDs get responses; others receive one short "not authorized" notice per minute and are logged.
- The bot only reacts to private chats and `message` updates.
- All SQL uses parameter binding. The bot token is redacted from logs and stored error text.
- URLs: only http/https, no credentials, no localhost/private IPs, max 2048 characters.
- The service runs as an unprivileged `kodez` user with a read-only filesystem except `data/`.
- Recommended: enable the firewall (`sudo ufw allow OpenSSH && sudo ufw enable`). The bot needs no inbound ports (it uses long polling).

## Troubleshooting
| Symptom | Fix |
|---|---|
| `Configuration error: BOT_TOKEN ...` in logs | Fix `.env`, then restart |
| `/setchannel` says "not an administrator" | Add the bot as channel admin with **Post messages** |
| "Channel not found" | Check the `@username` / `-100…` ID; the bot must be in the channel |
| Telegram rejected the URL | The link is not accepted by Telegram as a button URL; try another |
| Nothing happens | `journalctl -u kodez-autopost -n 100`; confirm your ID is in `ADMIN_IDS` |

## Project structure
```
kodez-instant-autopost/
├── bot.py               entry point (polling, wiring)
├── config.py            .env loading and validation
├── database.py          SQLite (aiosqlite): admins, settings, posts, error_log, processed_updates
├── middlewares.py       admin-only access + duplicate update protection
├── utils.py             small helpers
├── handlers/            start.py, photo.py, admin.py, errors.py
├── keyboards/inline.py  the two URL buttons
├── services/            publisher.py, url_validator.py
├── tests/               URL validator unit tests (python -m unittest discover -s tests)
├── systemd/kodez-autopost.service
├── install.sh  requirements.txt  .env.example  .gitignore  README.md
```

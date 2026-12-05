# KODEZ Instant AutoPost Button Bot
**Build. Automate. Scale.**

Send the bot a photo, video or GIF with a link in the caption and it publishes it to your Telegram
channel **immediately**, with two stacked inline buttons (`බලන්න` above `Download`), both opening your link.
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
| Photo, video or GIF + caption containing `https://example.com/file` | Posted instantly with `බලන්න` and `Download` buttons |
| Caption with several links | First valid link used, you are told |
| Media without caption / without valid link | Rejected, nothing published |
| Text, stickers, files, albums | Rejected with a hint |

Notes:
- Photos, videos and GIFs are re-sent by Telegram file ID: the bot downloads nothing and does not re-encode, so there is no size limit from the bot's side. Media sent as a "file/document" is not accepted; send it as regular media.
- If a network failure happens mid-publish, the bot says delivery is **unconfirmed** and asks you to check the channel before resending, to avoid duplicates.
- Photos that reach the bot long after they were sent (for example while it was offline) are rejected, controlled by `STALE_MESSAGE_SECONDS`, so nothing is published late by surprise.
- `/test` posts a silent test message to the channel and deletes it right away.

## Deploy from GitHub (recommended)
**A. Push the project to a private GitHub repo** (from your computer, inside the unzipped folder):
```bash
git init -b main && git add . && git commit -m "Initial commit"
git remote add origin git@github.com:YOUR_USER/kodez-instant-autopost.git
git push -u origin main
```
`.env`, the database and the virtualenv are git-ignored, so no secrets are uploaded.

**B. Give the VPS read-only access (deploy key)** on the VPS:
```bash
sudo ssh-keygen -t ed25519 -f /root/.ssh/kodez_deploy -N "" -C "kodez-vps"
sudo cat /root/.ssh/kodez_deploy.pub     # GitHub repo -> Settings -> Deploy keys -> Add (leave write access OFF)
printf 'Host github.com\n  IdentityFile /root/.ssh/kodez_deploy\n  IdentitiesOnly yes\n' | sudo tee -a /root/.ssh/config
sudo chmod 600 /root/.ssh/config
sudo ssh-keyscan github.com | sudo tee -a /root/.ssh/known_hosts >/dev/null
```

**C. Clone and install**
```bash
sudo apt update && sudo apt install -y git python3 python3-venv python3-pip
sudo git clone git@github.com:YOUR_USER/kodez-instant-autopost.git /opt/kodez-instant-autopost
cd /opt/kodez-instant-autopost
sudo ./install.sh --service
sudo nano .env && sudo systemctl restart kodez-autopost
```

**D. Update after every `git push`** (backs up data, pulls, restarts, auto-rolls back if the bot fails to start):
```bash
sudo /opt/kodez-instant-autopost/update.sh main
```

**E. Optional: auto-deploy on push** with the included GitHub Actions workflow (runs tests, then deploys).
1. On the VPS create a deploy login and allow only the update script:
```bash
sudo adduser --disabled-password --gecos "" deployer
echo 'deployer ALL=(root) NOPASSWD: /opt/kodez-instant-autopost/update.sh' | sudo tee /etc/sudoers.d/kodez-deploy
sudo chmod 440 /etc/sudoers.d/kodez-deploy
ssh-keygen -t ed25519 -f ./ci_key -N ""          # run on your computer
# put ci_key.pub into /home/deployer/.ssh/authorized_keys (mode 600, dir 700, owned by deployer)
```
2. GitHub repo -> Settings -> Secrets and variables -> Actions -> add:
`VPS_HOST` (IP/domain), `VPS_USER` (`deployer`), `VPS_SSH_KEY` (contents of `ci_key`),
`VPS_KNOWN_HOSTS` (output of `ssh-keyscan -H YOUR_VPS_IP`).
3. Every push to `main` now tests and deploys. Delete `ci_key` from your computer afterwards.

## Update safely (manual ZIP method)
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
├── handlers/            start.py, photo.py (shared media flow), video.py, admin.py, errors.py
├── keyboards/inline.py  the two URL buttons
├── services/            publisher.py, url_validator.py
├── tests/               URL validator unit tests (python -m unittest discover -s tests)
├── systemd/kodez-autopost.service
├── install.sh  requirements.txt  .env.example  .gitignore  README.md
```

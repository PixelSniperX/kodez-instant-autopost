#!/usr/bin/env bash
# KODEZ Instant AutoPost Button Bot - installer for Ubuntu (22.04 / 24.04)
#
# Usage:
#   ./install.sh              create the virtualenv and install dependencies
#   sudo ./install.sh --service   additionally create the 'kodez' user and the systemd service
set -euo pipefail

INSTALL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_NAME="kodez-autopost"
SERVICE_USER="kodez"
WITH_SERVICE=0

for arg in "$@"; do
  case "$arg" in
    --service) WITH_SERVICE=1 ;;
    -h|--help) sed -n '2,7p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

info() { printf '\033[1;32m[+]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[x]\033[0m %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- Python 3.12+
PYTHON_BIN=""
for candidate in python3.13 python3.12 python3; do
  if command -v "$candidate" >/dev/null 2>&1 \
     && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' 2>/dev/null; then
    PYTHON_BIN="$(command -v "$candidate")"
    break
  fi
done
if [[ -z "$PYTHON_BIN" ]]; then
  die "Python 3.12+ is required. On Ubuntu 24.04: sudo apt install python3 python3-venv python3-pip. On 22.04 use the deadsnakes PPA (see README)."
fi
info "Using $("$PYTHON_BIN" --version) at $PYTHON_BIN"

# ---------------------------------------------------------------- virtualenv + deps
if [[ ! -x "$INSTALL_DIR/.venv/bin/python" ]]; then
  info "Creating virtual environment..."
  "$PYTHON_BIN" -m venv "$INSTALL_DIR/.venv" \
    || die "Could not create the virtualenv. Install it with: sudo apt install python3-venv"
fi
info "Installing dependencies..."
"$INSTALL_DIR/.venv/bin/python" -m pip install --quiet --upgrade pip
"$INSTALL_DIR/.venv/bin/python" -m pip install --quiet -r "$INSTALL_DIR/requirements.txt"

# ---------------------------------------------------------------- .env
mkdir -p "$INSTALL_DIR/data"
if [[ ! -f "$INSTALL_DIR/.env" ]]; then
  cp "$INSTALL_DIR/.env.example" "$INSTALL_DIR/.env"
  chmod 600 "$INSTALL_DIR/.env"
  warn ".env created from .env.example. Edit it now: nano $INSTALL_DIR/.env"
else
  chmod 600 "$INSTALL_DIR/.env"
  info ".env already exists (kept as is)."
fi

# ---------------------------------------------------------------- systemd (optional)
if [[ "$WITH_SERVICE" -eq 1 ]]; then
  [[ "$EUID" -eq 0 ]] || die "--service must be run as root: sudo ./install.sh --service"
  command -v systemctl >/dev/null 2>&1 || die "systemd was not found on this system."
  case "$INSTALL_DIR" in
    /home/*|/root/*) warn "Installed under $INSTALL_DIR. Using /opt/kodez-instant-autopost is strongly recommended so the '$SERVICE_USER' user can read the files." ;;
  esac

  if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    info "Creating system user '$SERVICE_USER'..."
    useradd --system --home-dir "$INSTALL_DIR" --shell /usr/sbin/nologin "$SERVICE_USER"
  fi
  chown -R "$SERVICE_USER:$SERVICE_USER" "$INSTALL_DIR"
  chmod 750 "$INSTALL_DIR"
  chmod 600 "$INSTALL_DIR/.env"

  info "Installing /etc/systemd/system/$SERVICE_NAME.service ..."
  sed -e "s#/opt/kodez-instant-autopost#$INSTALL_DIR#g" \
      -e "s#^User=.*#User=$SERVICE_USER#" \
      -e "s#^Group=.*#Group=$SERVICE_USER#" \
      "$INSTALL_DIR/systemd/$SERVICE_NAME.service" > "/etc/systemd/system/$SERVICE_NAME.service"
  systemctl daemon-reload
  systemctl enable "$SERVICE_NAME" >/dev/null

  if grep -q "PASTE_YOUR_BOT_TOKEN_HERE" "$INSTALL_DIR/.env"; then
    warn "BOT_TOKEN is not configured yet. Edit .env, then run: sudo systemctl start $SERVICE_NAME"
  else
    info "Starting the service..."
    systemctl restart "$SERVICE_NAME"
    sleep 2
    systemctl --no-pager --lines=5 status "$SERVICE_NAME" || true
  fi
else
  info "Dependencies installed. To run manually:  $INSTALL_DIR/.venv/bin/python $INSTALL_DIR/bot.py"
  info "To install the systemd service:           sudo $INSTALL_DIR/install.sh --service"
fi

info "Done."

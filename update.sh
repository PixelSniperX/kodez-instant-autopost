#!/usr/bin/env bash
# Pull the latest code from GitHub and restart the bot, with backup and automatic rollback.
# Usage: sudo ./update.sh [branch]      (default branch: main)
# Your .env, data/ and .venv are never touched (they are not tracked by git).
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BRANCH="${1:-main}"
SERVICE="kodez-autopost"

die() { printf '\033[1;31m[x]\033[0m %s\n' "$*" >&2; exit 1; }
info() { printf '\033[1;32m[+]\033[0m %s\n' "$*"; }

[[ "$EUID" -eq 0 ]] || die "Run as root: sudo ./update.sh"
cd "$DIR"
[[ -d .git ]] || die "$DIR is not a git clone. See README: 'Deploy from GitHub'."
git_() { git -c safe.directory="$DIR" "$@"; }

OLD="$(git_ rev-parse HEAD)"
info "Current version: ${OLD:0:8}"

git_ fetch --prune origin
NEW="$(git_ rev-parse "origin/$BRANCH")"
if [[ "$OLD" == "$NEW" ]]; then
  info "Already up to date."
  exit 0
fi

info "Stopping service and backing up data..."
systemctl stop "$SERVICE" || true
mkdir -p backups
cp -a data "backups/data-$(date +%Y%m%d-%H%M%S)"
ls -1dt backups/data-* 2>/dev/null | tail -n +6 | xargs -r rm -rf   # keep the 5 newest

info "Updating to ${NEW:0:8} ..."
git_ reset --hard "origin/$BRANCH"
./install.sh --service

sleep 4
if systemctl is-active --quiet "$SERVICE"; then
  info "Update successful. Version ${NEW:0:8} is running."
else
  printf '\033[1;31m[x]\033[0m Service failed to start. Rolling back to %s ...\n' "${OLD:0:8}" >&2
  git_ reset --hard "$OLD"
  ./install.sh --service || true
  journalctl -u "$SERVICE" -n 30 --no-pager || true
  exit 1
fi

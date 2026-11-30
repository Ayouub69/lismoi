#!/usr/bin/env bash
# Met a jour Lis-moi si de nouveaux commits sont disponibles (lance par le timer systemd).
set -euo pipefail
INSTALL_DIR="${INSTALL_DIR:-/opt/lismoi}"
cd "$INSTALL_DIR"
git fetch --quiet origin
LOCAL="$(git rev-parse HEAD)"
REMOTE="$(git rev-parse '@{u}')"
if [ "$LOCAL" = "$REMOTE" ] && [ "${FORCE:-0}" != "1" ]; then
  exit 0
fi
echo "Mise a jour $LOCAL -> $REMOTE"
git pull --ff-only --quiet
docker compose up -d --build --remove-orphans
docker image prune -f >/dev/null 2>&1 || true
echo "Lis-moi mis a jour ($(git rev-parse --short HEAD))"

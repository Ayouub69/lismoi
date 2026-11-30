#!/usr/bin/env bash
# Installation de Lis-moi sur un VPS Debian/Ubuntu. A lancer en root (ou avec sudo) :
#   curl -fsSL https://raw.githubusercontent.com/Ayouub69/lismoi/main/deploy/install.sh | sudo bash
# ou, depuis un clone : sudo bash deploy/install.sh
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/Ayouub69/lismoi.git}"
INSTALL_DIR="${INSTALL_DIR:-/opt/lismoi}"
BRANCH="${BRANCH:-main}"

log() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
need_root() { if [ "$(id -u)" -ne 0 ]; then echo "Lancez ce script en root (sudo)." >&2; exit 1; fi; }
need_root

log "Outils de base"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git curl ca-certificates openssl >/dev/null

if ! command -v docker >/dev/null 2>&1; then
  log "Installation de Docker (script officiel get.docker.com)"
  curl -fsSL https://get.docker.com | sh
fi
if ! docker compose version >/dev/null 2>&1; then
  apt-get install -y -qq docker-compose-plugin >/dev/null
fi

if [ ! -d "$INSTALL_DIR/.git" ]; then
  log "Clonage du depot dans $INSTALL_DIR"
  if ! git clone --branch "$BRANCH" "$REPO_URL" "$INSTALL_DIR" 2>/dev/null; then
    echo
    echo "Le depot est prive : il faut une cle de deploiement."
    KEY="/root/.ssh/lismoi_deploy"
    if [ ! -f "$KEY" ]; then
      mkdir -p /root/.ssh && chmod 700 /root/.ssh
      ssh-keygen -t ed25519 -N "" -C "lismoi-deploy@$(hostname)" -f "$KEY" >/dev/null
    fi
    cat > /root/.ssh/config.lismoi <<CFG
Host github.com-lismoi
  HostName github.com
  User git
  IdentityFile $KEY
  IdentitiesOnly yes
CFG
    grep -q "Include config.lismoi" /root/.ssh/config 2>/dev/null || { printf 'Include config.lismoi\n' | cat - /root/.ssh/config 2>/dev/null > /root/.ssh/config.new || printf 'Include config.lismoi\n' > /root/.ssh/config.new; mv /root/.ssh/config.new /root/.ssh/config; }
    ssh-keyscan -t ed25519 github.com >> /root/.ssh/known_hosts 2>/dev/null
    echo
    echo "Ajoutez cette cle publique comme « Deploy key » (lecture seule) du depot GitHub,"
    echo "Settings > Deploy keys > Add deploy key, puis relancez ce script :"
    echo
    cat "$KEY.pub"
    echo
    exit 2
  fi
fi

cd "$INSTALL_DIR"
if git remote get-url origin | grep -q '^https://github.com/' && [ -f /root/.ssh/lismoi_deploy ]; then
  git remote set-url origin "git@github.com-lismoi:Ayouub69/lismoi.git"
fi

if [ ! -f .env ]; then
  log "Configuration initiale (.env)"
  cp .env.example .env
  SECRET="$(openssl rand -hex 32)"
  sed -i "s|^SECRET_KEY=.*|SECRET_KEY=$SECRET|" .env
  PUBLIC_IP="$(curl -fsS https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')"
  read -r -p "Nom de domaine (Entree pour utiliser ${PUBLIC_IP}.sslip.io) : " DOMAIN </dev/tty || DOMAIN=""
  DOMAIN="${DOMAIN:-${PUBLIC_IP}.sslip.io}"
  sed -i "s|^DOMAIN=.*|DOMAIN=$DOMAIN|; s|^BASE_URL=.*|BASE_URL=https://$DOMAIN|" .env
  read -r -s -p "Mot de passe de l'application : " PASSWORD </dev/tty; echo
  sed -i "s|^APP_PASSWORD=.*|APP_PASSWORD=$PASSWORD|" .env
  for VAR in ANTHROPIC_API_KEY GOOGLE_TTS_API_KEY ELEVENLABS_API_KEY OPENAI_API_KEY; do
    read -r -s -p "$VAR (Entree pour ignorer) : " VALUE </dev/tty; echo
    [ -n "$VALUE" ] && sed -i "s|^$VAR=.*|$VAR=$VALUE|" .env
  done
  chmod 600 .env
  echo "Vous pourrez modifier ces valeurs plus tard dans $INSTALL_DIR/.env puis relancer : docker compose up -d"
fi

if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
  log "Ouverture des ports 80 et 443 (ufw)"
  ufw allow 80/tcp >/dev/null && ufw allow 443/tcp >/dev/null
fi

log "Construction et demarrage"
docker compose up -d --build

log "Mise a jour automatique (toutes les 5 minutes, si de nouveaux commits existent)"
install -m 755 deploy/update.sh /usr/local/bin/lismoi-update
install -m 644 deploy/lismoi-update.service /etc/systemd/system/lismoi-update.service
install -m 644 deploy/lismoi-update.timer /etc/systemd/system/lismoi-update.timer
systemctl daemon-reload
systemctl enable --now lismoi-update.timer

DOMAIN="$(grep '^DOMAIN=' .env | cut -d= -f2-)"
log "Termine. Ouvrez https://$DOMAIN sur l'iPhone (Safari), connectez-vous, puis Partager > Sur l'ecran d'accueil."
docker compose ps

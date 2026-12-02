# Déploiement sur le VPS

Prérequis : un VPS Debian 12 / Ubuntu 22.04+ avec accès root, les ports 80 et 443 ouverts, et idéalement un nom de domaine (ou sous-domaine) pointant vers l'IP du VPS. Sans domaine, le script propose `IP.sslip.io`, qui fonctionne mais dépend d'un service tiers.

## 1. Clés d'API à préparer

| Clé | Rôle | Où l'obtenir |
|---|---|---|
| `ANTHROPIC_API_KEY` | OCR des images et PDF scannés, résumés | console.anthropic.com → API keys |
| `GOOGLE_TTS_API_KEY` (recommandée) | Voix Chirp 3 HD, 1 M caractères gratuits/mois | console.cloud.google.com : créer un projet, activer « Cloud Text-to-Speech API », activer la facturation (obligatoire même pour le palier gratuit), puis « Identifiants » → « Clé API ». Restreignez la clé à l'API Text-to-Speech. |
| `ELEVENLABS_API_KEY` (optionnelle) | Voix ElevenLabs | elevenlabs.io → Profile → API keys |
| `OPENAI_API_KEY` (optionnelle) | Voix OpenAI | platform.openai.com → API keys |

Une seule clé de voix suffit. Les voix se choisissent ensuite dans l'application (Réglages).

## 2. Installation

Le dépôt `Ayouub69/lismoi` est privé et ne contient aucun secret. Deux façons de l'installer :

**Option A (la plus simple) : rendre le dépôt public.** GitHub → dépôt `lismoi` → Settings → Danger zone → Change visibility → Public. Puis, sur le VPS en root :

```bash
curl -fsSL https://raw.githubusercontent.com/Ayouub69/lismoi/main/deploy/install.sh | sudo bash
```

**Option B : garder le dépôt privé.** Copiez le contenu de `deploy/install.sh` (depuis GitHub) dans un fichier `install.sh` sur le VPS (`nano install.sh`, coller, Ctrl+O, Ctrl+X), puis `sudo bash install.sh`. Le script s'arrête une première fois et affiche une **clé publique de déploiement**. Ajoutez-la sur GitHub : dépôt `lismoi` → Settings → Deploy keys → Add deploy key (lecture seule), puis relancez `sudo bash install.sh`. Vous pouvez aussi coller cette clé publique dans une session Claude Code, qui l'enregistrera pour vous.

Le script demande ensuite :

- le nom de domaine (Entrée pour `IP.sslip.io`) ;
- le mot de passe de l'application ;
- les clés d'API (Entrée pour ignorer celles que vous n'avez pas).

Puis il construit l'image, démarre `app` + `caddy` et installe le timer de mise à jour. Première ouverture : `https://VOTRE_DOMAINE` dans Safari sur l'iPhone → mot de passe → Partager → « Sur l'écran d'accueil ».

## 2 bis. VPS avec un nginx déjà présent

Si les ports 80/443 sont déjà occupés par nginx (un autre site sur le même VPS), le script le détecte : Caddy est désactivé (`COMPOSE_PROFILES=` vide dans `.env`), l'application écoute sur `127.0.0.1:8000`, un site nginx `lismoi.conf` est créé à partir de `deploy/nginx-lismoi.conf` et certbot obtient le certificat HTTPS (`certbot --nginx -d DOMAINE`). Le site existant n'est pas modifié. Pour changer de domaine ensuite : modifiez `DOMAIN` et `BASE_URL` dans `.env`, supprimez `/etc/nginx/sites-enabled/lismoi.conf`, puis relancez le script.

## 3. Mise à jour

Un timer systemd (`lismoi-update.timer`) vérifie GitHub toutes les 5 minutes et reconstruit l'application si de nouveaux commits existent sur `main`. Pour forcer :

```bash
sudo FORCE=1 lismoi-update
```

## 4. Changer la configuration

```bash
sudo nano /opt/lismoi/.env
cd /opt/lismoi && sudo docker compose up -d
```

## 5. Commandes utiles

```bash
cd /opt/lismoi
sudo docker compose ps                 # état des conteneurs
sudo docker compose logs -f app        # journal du serveur
sudo docker compose logs -f caddy      # certificats HTTPS
sudo journalctl -u lismoi-update       # mises à jour automatiques
sudo docker run --rm -v lismoi_lismoi_data:/data alpine du -sh /data   # espace utilisé
```

Les données (base SQLite, textes, MP3) sont dans le volume Docker `lismoi_lismoi_data`. Sauvegarde :

```bash
sudo docker run --rm -v lismoi_lismoi_data:/data -v "$PWD":/backup alpine tar czf /backup/lismoi-data.tgz /data
```

## 6. Dépannage

- **Certificat HTTPS absent** : vérifiez que le domaine pointe bien vers le VPS et que les ports 80/443 sont ouverts (`sudo ufw allow 80,443/tcp`). Journal : `docker compose logs caddy`.
- **« Format non pris en charge »** : extensions acceptées : pdf, docx, txt, md, html, epub, png, jpg, heic, webp, gif.
- **« Ce PDF semble scanné… »** : ajoutez `ANTHROPIC_API_KEY`.
- **Voix absente** : vérifiez la clé du fournisseur dans `.env` et le message d'erreur dans Réglages.

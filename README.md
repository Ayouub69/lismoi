# Lis-moi

Application web personnelle (iPhone, écran d'accueil) qui **lit vos documents à voix haute** : PDF, Word, captures d'écran, photos de pages, textes collés, pages web. Lecture mot à mot, avec une **option résumé** rédigée par Claude. Lecteur avec reprise là où vous vous êtes arrêté, vitesse réglable, commandes sur l'écran verrouillé, écoute hors ligne.

## Comment ça marche

1. Vous partagez un document (bouton Partager d'iOS via le raccourci, ou depuis l'appli).
2. Le serveur extrait le texte : PDF et Word en local, images et PDF scannés par OCR avec Claude.
3. Le texte est découpé puis lu par une voix de synthèse (Google Cloud, ElevenLabs ou OpenAI, au choix), assemblé en un MP3.
4. L'appli affiche le document dans la bibliothèque : lecture, résumé à la demande, texte consultable.

## Architecture

| Élément | Choix |
|---|---|
| Serveur | Python 3.12, FastAPI, SQLite, ffmpeg (`app/`) |
| OCR et résumé | API Claude (`claude-opus-5-5` par défaut, réglable avec `CLAUDE_MODEL`) |
| Voix | `app/tts/` : Google Cloud TTS (1 M caractères gratuits/mois), ElevenLabs, OpenAI, et un fournisseur « mock » silencieux pour les tests |
| Interface | PWA sans dépendance (`app/static/`), service worker pour le mode hors ligne |
| Déploiement | Docker Compose + Caddy (HTTPS automatique), mise à jour automatique depuis GitHub (`deploy/`) |

## Installation sur le VPS

Voir [docs/DEPLOIEMENT_VPS.md](docs/DEPLOIEMENT_VPS.md). En résumé, sur le VPS (Debian/Ubuntu, en root), avec le dépôt rendu public :

```bash
curl -fsSL https://raw.githubusercontent.com/Ayouub69/lismoi/main/deploy/install.sh | sudo bash
```

(Dépôt privé : copier `deploy/install.sh` sur le VPS et lancer `sudo bash install.sh` ; le script guide l'ajout d'une clé de déploiement.) Le script installe Docker, clone le dépôt dans `/opt/lismoi`, demande le domaine, le mot de passe et les clés d'API, démarre l'application et active la mise à jour automatique toutes les 5 minutes.

## Bouton Partager sur iPhone

Voir [docs/RACCOURCI_IOS.md](docs/RACCOURCI_IOS.md) : un raccourci iOS envoie le fichier partagé au serveur avec le jeton affiché dans Réglages.

## Développement local

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env   # puis renseignez au moins APP_PASSWORD et SECRET_KEY
set -a; . ./.env; set +a
uvicorn app.main:app --reload
```

Sans aucune clé de voix, le fournisseur `mock` produit du silence : utile pour tester l'interface. Tests :

```bash
pytest -q
```

## Coûts indicatifs

- Un document de 20 pages ≈ 50 000 caractères ≈ 50 minutes d'audio.
- Google Cloud TTS : gratuit jusqu'à 1 million de caractères par mois (≈ 20 documents de 20 pages), puis 16 à 30 $ par million.
- ElevenLabs : 10 000 crédits gratuits par mois (≈ 10 minutes) ; plan Creator 22 $ ≈ 100 000 crédits.
- OpenAI TTS : ≈ 0,015 $ par minute d'audio.
- Claude : seulement pour l'OCR des images/scans et les résumés. Une capture d'écran coûte quelques centimes ; un résumé de 20 pages moins de 10 centimes.

## Limites connues

- iOS ne permet pas le partage direct vers une web app : le raccourci iOS joue ce rôle.
- La lecture en arrière-plan depuis l'icône de l'écran d'accueil dépend de la version d'iOS ; si elle s'interrompt quand l'écran se verrouille, ouvrez l'appli dans Safari.
- Les documents partagés transitent par les API de voix (et Claude pour l'OCR) : à réserver aux documents non sensibles.

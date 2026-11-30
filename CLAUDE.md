# CLAUDE.md — Lis-moi

Application web personnelle qui lit des documents à voix haute (PDF, Word, images via OCR, textes, pages web), avec option résumé. Utilisateur unique, iPhone, hébergée sur un VPS. Projet indépendant du jeu Fātih.

## Règles
- Langue du projet : français (documents, messages de commit, interface). Code et identifiants en anglais ; commentaires sans accents dans les fichiers `.py`, `.sh`, `.ini`, `.env*`.
- Jamais de clé d'API ni de secret dans Git : tout passe par `.env` sur le VPS (voir `.env.example`).
- Rien n'est « fonctionnel » sans preuve : `pytest -q` doit passer ; une fonctionnalité d'interface est vérifiée avec une capture Playwright (viewport iPhone) ou un test manuel du créateur sur l'iPhone.
- Lecture mot à mot par défaut : le texte extrait n'est jamais réécrit (seule la mise en forme des lignes est nettoyée dans `app/textprep.py`). Le résumé est une option séparée.
- Modèle Claude : `claude-opus-5-5` par défaut (`CLAUDE_MODEL`), appels dans `app/llm.py` uniquement (OCR et résumé).
- Les documents de l'utilisateur ne sont pas sensibles (décision du créateur), mais on n'envoie aux API externes que ce qui est nécessaire.

## Structure
- `app/main.py` : API FastAPI et service des fichiers statiques. `app/jobs.py` : pipeline extraction → synthèse → MP3. `app/extract.py` : extraction par format. `app/tts/` : fournisseurs de voix (google, elevenlabs, openai, mock). `app/static/` : PWA (HTML, CSS, JS, service worker).
- `deploy/` : installation VPS (`install.sh`), mise à jour automatique (`update.sh` + timer systemd). `docker-compose.yml` + `Caddyfile` : app + HTTPS.
- `docs/` : déploiement VPS, raccourci iOS.
- `tests/` : pytest (fournisseur `mock`, pas de clé nécessaire).

## Commandes
- Tests : `. .venv/bin/activate && pytest -q`
- Serveur local : `TTS_PROVIDER=mock APP_PASSWORD=x SECRET_KEY=y uvicorn app.main:app --reload`
- Icônes : `python scripts/make_icons.py`

## Conventions Git
- Branche `main`, poussée directement (le VPS se met à jour tout seul en 5 minutes).
- Commits petits, en français, préfixés : `app:`, `ui:`, `tts:`, `deploy:`, `docs:`, `tests:`.

# Ngom — AI Video Translation & Voice-Cloning Dubbing (CPU + Docker)

Application web de traduction et de doublage vidéo avec clonage vocal, conçue pour fonctionner **100 % sur CPU** dans un environnement **Docker**.

## Architecture

- **Frontend (`frontend/`)** : Nuxt 4 + Nuxt UI 4 (upload / URL YouTube, sous-titres optionnels, Studio d'édition des timecodes & voix, `@sentry/nuxt` Issues & Logs).
- **API & Orchestrateur (`api/`)** : Rust (`Axum`) — gestion des tâches, persistance **SQLite** (`<MEDIA_DIR>/ngom.db` pour sauvegardes faciles) + `job.json` (+ Redis optionnel), streaming des médias, orchestration et **Sentry** (`sentry` + `tracing` Logs & Issues).
- **Worker IA CPU (`worker/`)** : Python (`FastAPI`) + **Sentry** (`sentry-sdk` FastAPI & `LoggingIntegration`) :
  - Ingestion vidéo & sous-titres : `yt-dlp` (avec support cookies Netscape `.txt`, `User-Agent` et runtime Node), `ffmpeg`, `pysrt`, `webvtt-py`
  - Séparation voix / musique : `Demucs` (`htdemucs`, CPU)
  - Transcription & Diarisation : `faster-whisper` (`int8` CPU, avec shim de compatibilité PyAV) + `pyannote.audio` (avec `HF_TOKEN` statique ou dynamique, sinon fallback acoustique sans token)
  - Traduction configurable : **Local / Compatible OpenAI** (Ollama, vLLM, LM Studio avec ou sans clé API), **OpenRouter**, **Gemini**, **OpenAI**, **DeepL**
  - Clonage vocal & TTS avec normalisation phonétique (`num2words`, `phonemizer`, lexique, `[[mot|phonétique]]`, `ipa:...`) : **NeuTTS** (`NeuTTSMini` / `neuphonic/neutts-mini-1` sur CPU avec enregistrement de voix) et **Kokoro ONNX** (cache par défaut dans `~/.cache/kokoro`)
  - Alignement & Mixage : `pyrubberband` (time-stretching sans changer le pitch), audio ducking & `ffmpeg`

## Démarrage rapide avec Docker

1. Copier le fichier d'environnement :
   ```bash
   cp .env.example .env
   ```
2. Configurer le moteur de traduction dans `.env` (`TRANSLATION_PROVIDER=local`, `openrouter`, `gemini`, `openai` ou `deepl`), ainsi que les options facultatives (`HF_TOKEN`, `OPENROUTER_API_KEY`, `LOCAL_LLM_API_KEY`, `PRONUNCIATION_LEXICON_PATH`).
   > Tous ces paramètres (URL LLM, modèle, lexique phonétique, `User-Agent`, options audio) peuvent aussi être saisis **après déploiement** directement dans la fenêtre **Paramètres** de l'interface web : ils sont sauvegardés dans **SQLite** (`GET/PUT /api/settings`, dans `<MEDIA_DIR>/ngom.db`), sans redémarrer les conteneurs (les clés API restent optionnelles en navigateur ou via `.env`). Un bouton **Télécharger les modèles** (`POST /api/setup/warmup`) permet également de précharger Whisper + le moteur TTS sélectionné, et un champ **Cookies YouTube** (`.txt` Netscape) est disponible en cas d'erreur 403.
   >
   > **Transcriptions en parallèle** :
   > - Sur une seule machine : augmentez `MAX_CONCURRENT_JOBS=2` et `WORKER_CONCURRENCY=2` (processus `uvicorn` parallèles avec verrous thread-safe sur les modèles).
   > - Multi-workers : définissez `WORKER_URLS=http://worker-1:8000,http://worker-2:8000` et `MAX_CONCURRENT_JOBS=2` pour répartir les tâches en round-robin (les tâches excédentaires restent en file d'attente `queued`).
3. Lancer les services :
   - **Avec les images publiques Docker Hub (`devmaster2023/ngom-*`) — le plus rapide (aucune compilation locale)** :
     ```bash
     docker compose pull
     docker compose up -d
     ```
     *(Pour utiliser l'image autonome **`devmaster2023/ngom-worker:full`** qui embarque déjà les modèles `faster-whisper`, `Kokoro ONNX`, `NeuTTSMini` et `Demucs` sans Ollama, remplacez le tag `:latest` du service `worker` par `:full` ou définissez `WORKER_IMAGE_TAG=full`.)*
   - **Ou en recompilant localement (avec LLM local Ollama : décommenter `ollama` dans `docker-compose.yml`)** :
     ```bash
     docker compose up --build -d
     docker compose exec ollama ollama pull llama3.2:3b
     ```
   - **Avec OpenRouter / OpenAI / Gemini / DeepL / serveur compatible OpenAI externe** :
     ```bash
     docker compose up --build -d
     ```
   > **CI/CD Docker Hub** : le workflow [docker-publish.yml](.github/workflows/docker-publish.yml) reconstruit, teste (`smoke-test`) et publie automatiquement les images sur Docker Hub à chaque push sur `main`, avec sauvegarde `:rollback` et restauration automatique de `:latest` en cas d'échec (configurez les secrets GitHub `DOCKER_USERNAME` et `DOCKER_PASSWORD`).
4. Ouvrir l'interface web sur [http://localhost:3000](http://localhost:3000).
5. (Optionnel) Lancer le test d'intégration bout-en-bout une fois les conteneurs démarrés :
   ```bash
   chmod +x scripts/smoke_test.sh
   ./scripts/smoke_test.sh
   ```

## Test en local (sans Docker)

Si vous souhaitez tester chaque service directement sur votre machine après téléchargement :

### Prérequis système
- **Python 3.12** (recommandé ; Python 3.15 n'a pas de wheel `onnxruntime` pour `faster-whisper`), **Rust (cargo)**, **Node.js 22+** (avec `npm`)
- Outils audio/système : `ffmpeg`, `espeak-ng`, `rubberband-cli` (et `redis-server` optionnel)

### 1. Lancer les tests unitaires
```bash
# Tests phonétiques (légers, sans dépendances lourdes)
python3 -m unittest worker/tests/test_phonetics.py

# Vérification compilation Python & Rust
python3 -m compileall -q worker/app
cargo check --manifest-path api/Cargo.toml
```

### 2. Démarrer les 3 services en local (3 terminaux)

**Terminal 1 — Worker IA Python (`:8000`)**
```bash
cd worker
# Use Python 3.12: 3.15 has no onnxruntime wheel and breaks faster-whisper
python3.12 -m venv .venv && source .venv/bin/activate
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
pip install git+https://github.com/neuphonic/neutts.git || true
mkdir -p /tmp/ngom_media
MEDIA_DIR=/tmp/ngom_media uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

**Terminal 2 — API Rust (`:8080`)**
```bash
cd api
# On Fedora/Bluefin (Homebrew OpenSSL): OPENSSL_DIR=$(brew --prefix openssl)
MEDIA_DIR=/tmp/ngom_media WORKER_URL=http://localhost:8000 cargo run
```
*(Si Redis tourne en local, ajoutez `REDIS_URL=redis://127.0.0.1:6379`; sinon l'API bascule automatiquement sur la persistance disque `job.json`.)*

**Terminal 3 — Frontend Nuxt (`:3000`)**
```bash
cd frontend
npm install
NUXT_PUBLIC_API_BASE=http://localhost:8080 npm run dev
```

Ouvrez ensuite [http://localhost:3000](http://localhost:3000).

### Lancer les 3 services en une commande (Linux)

```bash
./scripts/run_local.sh
```

Le script arrête d'abord toute instance précédente (ports 8000/8080/3000), puis démarre worker, API et frontend. Logs dans `/tmp/opencode/ngom-*.log`. `Ctrl+C` arrête tout.

## Déploiement sur Dokploy

Utilisez le fichier dédié [docker-compose.dokploy.yml](docker-compose.dokploy.yml) (configuré avec `dokploy-network`, `expose` sans conflit de ports et labels Traefik Let's Encrypt) :

1. Dans **Dokploy**, créez un service **Docker Compose** pointant sur ce dépôt avec **Compose Path** = `docker-compose.dokploy.yml`.
2. Définissez dans l'onglet **Environment** :
   - `FRONTEND_DOMAIN=ngom.votre-domaine.com`
   - `API_DOMAIN=api.ngom.votre-domaine.com`
   - `NUXT_PUBLIC_API_BASE=https://api.ngom.votre-domaine.com`
   - Vos variables de traduction (`TRANSLATION_PROVIDER`, `GEMINI_API_KEY`, `HF_TOKEN`, etc.).
3. Cliquez sur **Deploy**.

### Rollback automatique en cas d'échec
- **En mode Dokploy / Docker Swarm** : [docker-compose.dokploy.yml](docker-compose.dokploy.yml) inclut des `healthcheck` sur `worker`, `api` et `frontend` ainsi que `deploy.update_config.failure_action: rollback` et `deploy.rollback_config`.
- **En mode Docker Compose standard** : utilisez le script [deploy_with_rollback.sh](scripts/deploy_with_rollback.sh) qui sauvegarde les images saines avant mise à jour et restaure automatiquement la version précédente si un healthcheck échoue :
  ```bash
  chmod +x scripts/deploy_with_rollback.sh
  ./scripts/deploy_with_rollback.sh
  ```

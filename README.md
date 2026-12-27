# Ngom — AI Video Translation & Voice-Cloning Dubbing (CPU + Docker)

Application web de traduction et de doublage vidéo avec clonage vocal, conçue pour fonctionner **100 % sur CPU** dans un environnement **Docker**.

## Architecture

- **Frontend (`frontend/`)** : Nuxt 4 + Nuxt UI 4 (upload / URL YouTube, sous-titres optionnels, Studio d'édition des timecodes & voix).
- **API & Orchestrateur (`api/`)** : Rust (`Axum`) — gestion des tâches, streaming des médias et orchestration.
- **Worker IA CPU (`worker/`)** : Python (`FastAPI`) :
  - Ingestion vidéo & sous-titres : `yt-dlp`, `ffmpeg`, `pysrt`, `webvtt-py`
  - Séparation voix / musique : `Demucs` (`htdemucs`, CPU)
  - Transcription & Diarisation : `faster-whisper` (`int8` CPU) + `pyannote.audio`
  - Traduction configurable : **Local** (Ollama / serveur compatible OpenAI) ou **Cloud** (Gemini, OpenAI, DeepL)
  - Clonage vocal : **NeuTTS** (`neuphonic/neutts-mini-1` sur CPU, 9 langues)
  - Alignement & Mixage : `pyrubberband` (time-stretching sans changer le pitch), audio ducking & `ffmpeg`

## Démarrage rapide avec Docker

1. Copier le fichier d'environnement :
   ```bash
   cp .env.example .env
   ```
2. Configurer le moteur de traduction dans `.env` (`TRANSLATION_PROVIDER=local`, `gemini`, `openai` ou `deepl`).
3. Lancer les services :
   - **Avec LLM local (Ollama dans Docker)** :
     ```bash
     docker compose --profile local-llm up --build -d
     docker compose exec ollama ollama pull qwen2.5:7b
     ```
   - **Avec une API Cloud (Gemini / OpenAI / DeepL)** :
     ```bash
     docker compose up --build -d
     ```
4. Ouvrir l'interface web sur [http://localhost:3000](http://localhost:3000).
5. (Optionnel) Lancer le test d'intégration bout-en-bout une fois les conteneurs démarrés :
   ```bash
   chmod +x scripts/smoke_test.sh
   ./scripts/smoke_test.sh
   ```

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

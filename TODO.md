# TODO — Prochaines étapes pour Ngom

Ce document suit l'avancement des tâches pour finaliser et industrialiser le projet **Ngom**.

## 1. Tests d'intégration & Docker
- [ ] Construire et lancer la stack complète avec `docker compose up --build` sur un environnement Docker hôte.
- [ ] Tester le téléchargement d'une vidéo YouTube (`yt-dlp`), l'upload local `.mp4` et l'import de sous-titres `.srt` / `.vtt`.
- [ ] Vérifier le téléchargement et le cache persistant des modèles (`Demucs`, `faster-whisper`, `NeuTTS Mini 1`) dans le volume `model_cache`.
- [ ] Valider le mode LLM local en décommentant `ollama` (`alpine/ollama:latest` + `llama3.2:3b`) dans `docker-compose.yml`.

## 2. Pipeline IA & Audio (`worker/`)
- [ ] Ajouter un fallback de diarisation acoustique sans token HuggingFace (ex. clustering d'embeddings vocaux légers `resemblyzer` / `speechbrain`) lorsque `HF_TOKEN` n'est pas configuré.
- [ ] Permettre la sélection dynamique du variant NeuTTS (`neutts-mini-1`, `neutts-nano`, `neutts-air`) depuis l'interface ou la config.
- [x] Ajouter la régénération d'un seul segment TTS (`POST /regenerate_segment`) sans relancer tout le doublage.
- [x] Supporter le lissage des transitions audio (fade-in / fade-out de 20 ms) et le mixage multi-pistes lorsque deux speakers se chevauchent.

## 3. API & Orchestration (`api/`)
- [ ] Connecter `redis` dans l'API Rust pour une vraie file de jobs asynchrone avec reprise après crash (`deadpool-redis` / `redis-rs`).
- [x] Remplacer le polling côté frontend par des événements temps réel (**SSE** `/api/jobs/:id/events`) pour suivre la progression en direct.
- [ ] Ajouter la configuration dynamique des clés API / URL Ollama via une route sécurisée (ou headers par session) sans redémarrer les conteneurs.

## 4. Frontend Nuxt 4 + Nuxt UI 4 (`frontend/`)
- [x] Ajouter une fenêtre de **Paramètres** (`UModal`) pour configurer les options audio (`max_speedup_ratio`, `ducking_db`).
- [x] Améliorer le Studio avec synchronisation au clic entre le lecteur vidéo et les timecodes de la timeline.
- [x] Ajouter le téléchargement de la piste audio seule (`.wav`).
- [ ] Ajouter l'option de sous-titres incrustés (*hardsubs* via `ffmpeg`).

## 5. CI/CD & Qualité
- [x] Ajouter un workflow GitHub Actions (`.github/workflows/ci.yml`) pour exécuter `cargo check`, `py_compile` et la validation Docker Compose.

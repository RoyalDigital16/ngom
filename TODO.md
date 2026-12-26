# TODO — Prochaines étapes pour Ngom

Ce document liste les tâches restantes pour finaliser et industrialiser le projet **Ngom**.

## 1. Tests d'intégration & Docker
- [ ] Construire et lancer la stack complète avec `docker compose up --build` sur un environnement Docker hôte.
- [ ] Tester le téléchargement d'une vidéo YouTube (`yt-dlp`), l'upload local `.mp4` et l'import de sous-titres `.srt` / `.vtt`.
- [ ] Vérifier le téléchargement et le cache persistant des modèles (`Demucs`, `faster-whisper`, `NeuTTS Mini 1`) dans le volume `model_cache`.
- [ ] Valider le mode LLM local en décommentant `ollama` (`alpine/ollama:latest` + `llama3.2:3b`) dans `docker-compose.yml`.

## 2. Pipeline IA & Audio (`worker/`)
- [ ] Ajouter un fallback de diarisation acoustique sans token HuggingFace (ex. clustering d'embeddings vocaux légers `resemblyzer` / `speechbrain`) lorsque `HF_TOKEN` n'est pas configuré.
- [ ] Permettre la sélection dynamique du variant NeuTTS (`neutts-mini-1`, `neutts-nano`, `neutts-air`) depuis l'interface ou la config.
- [ ] Ajouter la régénération d'un seul segment TTS (sans relancer tout le doublage) après modification dans le Studio.
- [ ] Supporter le lissage des transitions audio (fade-in / fade-out de 20 ms) et le mixage multi-pistes lorsque deux speakers se chevauchent.

## 3. API & Orchestration (`api/`)
- [ ] Connecter `redis` dans l'API Rust pour une vraie file de jobs asynchrone avec reprise après crash (`deadpool-redis` / `redis-rs`).
- [ ] Remplacer le polling côté frontend par des événements temps réel (**SSE** ou **WebSocket** `/api/jobs/:id/events`) pour afficher la progression étape par étape (`Demucs`, `Whisper`, `Traduction`, `NeuTTS`, `FFmpeg`).
- [ ] Ajouter la configuration dynamique des clés API / URL Ollama via une route sécurisée (ou headers par session) sans redémarrer les conteneurs.

## 4. Frontend Nuxt 4 + Nuxt UI 4 (`frontend/`)
- [ ] Ajouter une fenêtre de **Paramètres** pour configurer le fournisseur de traduction et les options audio (`MAX_SPEEDUP_RATIO`, `DUCKING_DB`).
- [ ] Améliorer le Studio avec synchronisation au clic entre le lecteur vidéo et les timecodes de la timeline.
- [ ] Ajouter le téléchargement de la piste audio seule (`.wav` / `.mp3`) et des sous-titres incrustés (*hardsubs* en option `ffmpeg`).

## 5. CI/CD & Qualité
- [ ] Ajouter un workflow GitHub Actions (`.github/workflows/ci.yml`) pour exécuter `cargo check`, `pytest` / `unittest`, `nuxt typecheck` et le lint Docker.

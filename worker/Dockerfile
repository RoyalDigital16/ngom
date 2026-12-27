FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# System dependencies: ffmpeg, espeak-ng (NeuTTS), rubberband (time-stretching), yt-dlp deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    ffmpeg \
    espeak-ng \
    libespeak-ng1 \
    rubberband-cli \
    librubberband-dev \
    libsndfile1 \
    git \
    curl \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install CPU-only PyTorch first to keep image lean on CPU environments
RUN pip install --upgrade pip && \
    pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt ./
RUN CMAKE_BUILD_PARALLEL_LEVEL=4 pip install -r requirements.txt

# Install NeuTTS (Neuphonic) for CPU voice cloning
RUN pip install neutts

COPY app ./app
COPY scripts/preload_models.py ./scripts/preload_models.py

ARG PRELOAD_MODELS=false
ARG PRELOAD_CACHE_BUST=1
RUN --mount=type=secret,id=ca_bundle \
    --mount=type=secret,id=hf_token \
    if [ "$PRELOAD_MODELS" = "true" ]; then \
      if [ -f /run/secrets/ca_bundle ]; then export SSL_CERT_FILE=/run/secrets/ca_bundle; fi; \
      if [ -f /run/secrets/hf_token ]; then export HF_TOKEN="$(cat /run/secrets/hf_token)"; fi; \
      PYTHONPATH=/app python3 /app/scripts/preload_models.py; \
    fi

EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers ${WORKER_CONCURRENCY:-1}"]

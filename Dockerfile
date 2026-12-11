# Whisker self-hosted web app and transcription engine.
#
# Base: python:3.11-slim with the React frontend built in a Node stage.
# CUDA runtime arrives via the pip wheels (nvidia-cublas-cu12, nvidia-cudnn-cu12,
# nvidia-cuda-nvrtc-cu12) in backend/requirements.txt. Mount the GPU
# (`docker run --gpus all`) for CUDA mode, or set WHISPER_DEVICE=cpu and
# WHISPER_COMPUTE=int8 to run on CPU.
FROM node:22-slim AS frontend-build

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_DISABLE_SYMLINKS_WARNING=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    WHISPER_MODEL=large-v3 \
    WHISPER_DEVICE=cuda \
    WHISPER_COMPUTE=float16 \
    WHISPER_MODEL_DIR=/models \
    WHISKER_HOST=0.0.0.0 \
    WHISKER_PORT=8765

RUN apt-get update \
 && apt-get install --no-install-recommends -y \
        ffmpeg \
        nodejs \
        ca-certificates \
        curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt

RUN pip install --upgrade pip \
 && pip install -r /app/backend/requirements.txt \
 && pip install "huggingface_hub[cli]>=0.30.0"

# Pre-bake the large-v3 weights so first-job cold start is fast. Pass
# `--build-arg BAKE_MODEL=0` for a smaller image that downloads weights on
# first transcription.
ARG BAKE_MODEL=1
RUN if [ "$BAKE_MODEL" = "1" ]; then \
        mkdir -p /models/large-v3 \
     && huggingface-cli download \
            Systran/faster-whisper-large-v3 \
            --local-dir /models/large-v3 \
            --local-dir-use-symlinks False; \
    else \
        echo "BAKE_MODEL=0: weights will be downloaded on first transcription"; \
    fi

COPY backend /app/backend
COPY --from=frontend-build /frontend/dist /app/frontend/dist

EXPOSE 8765

ENTRYPOINT ["python", "-m", "backend.cli"]
CMD ["serve"]

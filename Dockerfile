# Whisker self-hosted web app and transcription engine.
#
# Base: python:3.11-slim with the React frontend built in a Node stage.
# Runs on CPU int8 by default. CUDA runtime libraries arrive via the pip wheels
# (nvidia-cublas-cu12, nvidia-cudnn-cu12, nvidia-cuda-nvrtc-cu12) and are
# registered with ldconfig so `--gpus all` works on Linux containers when
# WHISPER_DEVICE=cuda and WHISPER_COMPUTE=int8_float16 (or float16) are set.
FROM node:22-slim AS frontend-build

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.11-slim AS base

ARG WHISKER_VERSION=0.20.0

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_DISABLE_SYMLINKS_WARNING=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    WHISKER_VERSION=${WHISKER_VERSION} \
    WHISKER_DATA_DIR=/data \
    WHISPER_MODEL_DIR=/models \
    WHISPER_MODEL=large-v3-turbo \
    WHISPER_DEVICE=cpu \
    WHISPER_COMPUTE=int8 \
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
 && python -c "import glob, site; dirs = [d for p in site.getsitepackages() for d in glob.glob(p + '/nvidia/*/lib')]; open('/etc/ld.so.conf.d/nvidia-pip.conf', 'w').write('\n'.join(sorted(set(dirs))) + '\n')" \
 && ldconfig

# Pre-bake the configured Whisper model weights into WHISPER_MODEL_DIR so
# first-job cold start is fast. Pass `--build-arg BAKE_MODEL=0` for a smaller
# image that downloads weights on first transcription.
ARG BAKE_MODEL=1
RUN mkdir -p /data /models \
 && if [ "$BAKE_MODEL" = "1" ]; then \
        python -c "import os; from faster_whisper import download_model; download_model(os.environ['WHISPER_MODEL'], cache_dir=os.environ['WHISPER_MODEL_DIR'])"; \
    else \
        echo "BAKE_MODEL=0: weights will be downloaded on first transcription"; \
    fi

COPY backend /app/backend
COPY --from=frontend-build /frontend/dist /app/frontend/dist

RUN useradd --system --create-home --home-dir /home/whisker --shell /usr/sbin/nologin whisker \
 && chown -R whisker:whisker /app /data /models

USER whisker

EXPOSE 8765

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -sf http://127.0.0.1:${WHISKER_PORT}/api/about || exit 1

ENTRYPOINT ["python", "-m", "backend.cli"]
CMD ["serve"]

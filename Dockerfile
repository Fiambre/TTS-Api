# Imagen base ligera con Python 3.10
FROM python:3.10-slim

# Evitar prompts en apt
ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Dependencias del sistema para Coqui TTS, audio y phonemizer
# - libsndfile1: lectura/escritura de WAV/OGG
# - ffmpeg: opcional para conversión a mp3
# - espeak-ng: backend para phonemizer (mejora pronunciación)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libsndfile1 \
    ffmpeg \
    espeak-ng \
    libespeak-ng1 \
  && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Requisitos de Python (FastAPI, Uvicorn, Coqui TTS, Torch CPU)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copiamos la app
COPY app ./app

# (Opcional) Pre-descarga del modelo para reducir cold-start
# Puedes cambiar COQUI_TTS_MODEL en tiempo de build si prefieres otro.
ARG COQUI_TTS_MODEL="tts_models/es/css10/vits"
RUN python - <<'PY'
from TTS.api import TTS
import os
model = os.environ.get("COQUI_TTS_MODEL", "tts_models/es/css10/vits")
TTS(model)  # Dispara descarga a la cache de Coqui
print("Modelo predescargado:", model)
PY

# Puerto expuesto (FastAPI)
EXPOSE 8000

# Variables por defecto
ENV COQUI_TTS_MODEL="tts_models/es/css10/vits" \
    UVICORN_HOST="0.0.0.0" \
    UVICORN_PORT="8000" \
    UVICORN_WORKERS="1"

# Comando de arranque
CMD ["bash", "-lc", "uvicorn app.main:app --host ${UVICORN_HOST} --port ${UVICORN_PORT} --workers ${UVICORN_WORKERS}"]

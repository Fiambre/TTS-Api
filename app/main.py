from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import BaseModel, Field
from typing import Optional, Literal
from threading import Lock
import io
import os

from TTS.api import TTS

app = FastAPI(title="Coqui TTS API", version="1.0.0", docs_url="/")
_model_lock = Lock()
_tts = None

DEFAULT_MODEL = os.environ.get("COQUI_TTS_MODEL", "tts_models/es/css10/vits")

def load_model(model_name: str = DEFAULT_MODEL):
    global _tts
    with _model_lock:
        if _tts is None or getattr(_tts, "model_name", None) != model_name:
            tts = TTS(model_name)
            # Guardamos el nombre para saber qué está cargado
            tts.model_name = model_name
            _tts = tts

class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, description="Texto a sintetizar")
    model: Optional[str] = Field(None, description="ID del modelo Coqui TTS (ej. tts_models/es/css10/vits)")
    speaker: Optional[str] = Field(None, description="ID de voz si el modelo es multi-speaker")
    sample_rate: Optional[int] = Field(22050, description="Frecuencia de muestreo (Hz)")
    speed: Optional[float] = Field(1.0, ge=0.5, le=2.0, description="Velocidad de habla (0.5–2.0)")
    format: Literal["wav", "mp3"] = Field("wav", description="Formato de salida")

@app.on_event("startup")
def _startup():
    load_model(DEFAULT_MODEL)

@app.get("/health")
def health():
    return {"status": "ok", "model": getattr(_tts, "model_name", DEFAULT_MODEL)}

@app.get("/models")
def list_models():
    # Devuelve algunos modelos útiles (no descarga), y el actual
    # Nota: Para listar TODOs, habría que consultar TTS.list_models()
    return JSONResponse({
        "current": getattr(_tts, "model_name", DEFAULT_MODEL),
        "suggested": [
            "tts_models/es/css10/vits",       # Español (single-speaker)
            "tts_models/multilingual/multi-dataset/your_tts",  # Multilenguaje, multispeaker
            "tts_models/en/ljspeech/tacotron2-DDC",            # Inglés de demo
        ]
    })

@app.post("/tts")
def tts_endpoint(req: TTSRequest):
    # Cambia de modelo on-the-fly si se pide uno distinto
    model_to_use = req.model or getattr(_tts, "model_name", DEFAULT_MODEL)
    if model_to_use != getattr(_tts, "model_name", None):
        load_model(model_to_use)

    if _tts is None:
        raise HTTPException(status_code=500, detail="Modelo no cargado")

    # Sintetiza a memoria
    wav_bytes = io.BytesIO()

    # Algunos modelos soportan parámetros como speaker, speed, sample_rate
    # La API de Coqui TTS abstrae bastantes de estos, pero no todos los modelos soportan todo.
    try:
        # tts_to_file escribe a disco; usamos tts(...) para obtener numpy y luego codificar.
        # Para simplificar, usamos tts_to_file a un buffer WAV vía soundfile.
        # Coqui TTS no escribe directamente a bytes, así que hacemos workaround:
        import soundfile as sf
        import numpy as np

        # Genera audio como numpy array (floats) + sr
        wav = _tts.tts(
            text=req.text,
            speaker=req.speaker,
            speed=req.speed,
        )

        sr = req.sample_rate or 22050
        # Aseguramos float32
        if wav.dtype != np.float32:
            wav = wav.astype(np.float32)

        if req.format == "wav":
            sf.write(wav_bytes, wav, sr, format="WAV")
            wav_bytes.seek(0)
            return StreamingResponse(
                wav_bytes,
                media_type="audio/wav",
                headers={"Content-Disposition": 'inline; filename="speech.wav"'}
            )
        else:
            # MP3: usamos soundfile -> WAV -> ffmpeg para convertir en memoria
            tmp_wav = io.BytesIO()
            sf.write(tmp_wav, wav, sr, format="WAV")
            tmp_wav.seek(0)

            # Convertimos con pydub (usa ffmpeg instalado en el contenedor)
            from pydub import AudioSegment
            audio = AudioSegment.from_file(tmp_wav, format="wav")
            mp3_bytes = io.BytesIO()
            audio.export(mp3_bytes, format="mp3", bitrate="192k")
            mp3_bytes.seek(0)

            return StreamingResponse(
                mp3_bytes,
                media_type="audio/mpeg",
                headers={"Content-Disposition": 'inline; filename="speech.mp3"'}
            )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al sintetizar: {e}")


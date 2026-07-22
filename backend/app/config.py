from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

ENV_FILE = Path(__file__).resolve().parents[2] / '.env'
load_dotenv(ENV_FILE)
DOTENV_VALUES = dotenv_values(ENV_FILE)


ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
RENDER_DIR = DATA_DIR / "renders"
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'filmagent.db'}")
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024 * 1024)))
HLS_IMPORT_TIMEOUT_SECONDS = max(60, int(os.getenv("HLS_IMPORT_TIMEOUT_SECONDS", "1800")))
HLS_NETWORK_TIMEOUT_MICROSECONDS = max(1_000_000, int(os.getenv("HLS_NETWORK_TIMEOUT_MICROSECONDS", "30000000")))
PORTABLE_FFMPEG = ROOT_DIR / "tools" / "ffmpeg" / "node_modules" / "ffmpeg-static" / "ffmpeg.exe"
FFMPEG_BIN = os.getenv("FFMPEG_BIN") or (str(PORTABLE_FFMPEG) if PORTABLE_FFMPEG.is_file() else "ffmpeg")
FFPROBE_BIN = os.getenv("FFPROBE_BIN") or "ffprobe"
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")
SETTINGS_ENCRYPTION_KEY = os.getenv("SETTINGS_ENCRYPTION_KEY", "")
ALLOW_DEVELOPMENT_TEMPLATE = os.getenv("ALLOW_DEVELOPMENT_TEMPLATE", "true").lower() == "true"
DEFAULT_LLM_BASE_URL = os.getenv("DEFAULT_LLM_BASE_URL", "https://api.moreai.cloud/v1")
DEFAULT_LLM_MODEL = os.getenv("DEFAULT_LLM_MODEL", "MiniMax-M3")
ASR_BASE_URL = os.getenv("ASR_BASE_URL", "")
ASR_API_KEY = os.getenv("ASR_API_KEY", "")
ASR_MODEL = os.getenv("ASR_MODEL", "whisper-1")
ASR_CHUNK_SECONDS = max(15, int(os.getenv("ASR_CHUNK_SECONDS", "60")))
ASR_RETRY_ATTEMPTS = max(1, int(os.getenv("ASR_RETRY_ATTEMPTS", "3")))
# MOSS uses the OpenAI-compatible /v1/audio/speech request shape. Keep its
# credential separate from the text-model key because the providers differ.
MOSS_TTS_ENDPOINT = os.getenv("MOSS_TTS_ENDPOINT", "https://api.mosi.cn/v1/audio/speech")
MOSS_TTS_MODEL = "moss-tts"
MOSS_TTS_VERSION = "flash-20260626"
MOSS_API_KEY = os.getenv("MOSS_API_KEY") or str(DOTENV_VALUES.get("MOSS_API_KEY") or "")
MOSS_TTS_VOICE_ID = "17b9ed45-a371-49f0-a13d-62aed32f7a9f"
MUSIC_ENDPOINT = os.getenv("MUSIC_ENDPOINT", "https://api.moreai.cloud/v1/music_generation")
MUSIC_MODEL = os.getenv("MUSIC_MODEL", "music-2.6")


def ensure_data_directories() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    RENDER_DIR.mkdir(parents=True, exist_ok=True)


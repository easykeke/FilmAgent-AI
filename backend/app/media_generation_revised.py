from __future__ import annotations

import base64
import binascii
import hashlib
import json
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .config import FFMPEG_BIN, MOSS_TTS_ENDPOINT, MOSS_TTS_MODEL, MOSS_TTS_VERSION, MOSS_TTS_VOICE_ID, MUSIC_ENDPOINT, MUSIC_MODEL
from .delivery import narration_beats
from .video import RoughCutError, command_available


class MediaGenerationError(RuntimeError):
    pass


# These aliases preserve the existing renderer cache and timing helpers while
# making MOSS the only automatic-voice provider on the active code path.
TTS_ENDPOINT = MOSS_TTS_ENDPOINT
TTS_MODEL = MOSS_TTS_MODEL
TTS_VERSION = MOSS_TTS_VERSION
TTS_VOICE_ID = MOSS_TTS_VOICE_ID


@dataclass(frozen=True)
class VoiceoverSynthesisResult:
    audio_path: Path
    duration_seconds: float
    timing: list[dict]


def _run(arguments: list[str], timeout: int = 900) -> None:
    try:
        result = subprocess.run(arguments, capture_output=True, text=True, timeout=timeout, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise MediaGenerationError("FFmpeg could not prepare generated audio") from exc
    if result.returncode != 0:
        raise MediaGenerationError(f"FFmpeg audio processing failed: {(result.stderr or result.stdout)[-800:]}")


def _audio_bytes(value: str) -> bytes:
    value = value.strip()
    if value.startswith("data:") and "," in value:
        value = value.split(",", 1)[1]
    compact = "".join(value.split())
    if len(compact) >= 2 and len(compact) % 2 == 0:
        try:
            return bytes.fromhex(compact)
        except ValueError:
            pass
    try:
        return base64.b64decode(compact, validate=True)
    except binascii.Error as exc:
        raise MediaGenerationError("Media API returned an unsupported audio payload") from exc


def _find_media_value(payload: object) -> str | None:
    if isinstance(payload, dict):
        for key in ("audio_url", "url", "audio", "audio_data", "data"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value
        for value in payload.values():
            found = _find_media_value(value)
            if found:
                return found
    if isinstance(payload, list):
        for item in payload:
            found = _find_media_value(item)
            if found:
                return found
    return None


def _write_response_audio(response: httpx.Response, output_path: Path, api_key: str) -> None:
    content_type = response.headers.get("content-type", "").lower()
    if "json" not in content_type:
        output_path.write_bytes(response.content)
        return
    try:
        value = _find_media_value(response.json())
    except json.JSONDecodeError as exc:
        raise MediaGenerationError("Media API returned invalid JSON") from exc
    if not value:
        raise MediaGenerationError("Media API response did not include audio data or a download URL")
    if urlparse(value).scheme in {"http", "https"}:
        try:
            downloaded = httpx.get(value, headers={"Authorization": f"Bearer {api_key}"}, timeout=300)
            downloaded.raise_for_status()
        except httpx.HTTPError as exc:
            raise MediaGenerationError(f"Could not download generated audio: {exc}") from exc
        output_path.write_bytes(downloaded.content)
    else:
        output_path.write_bytes(_audio_bytes(value))


def _request_audio(endpoint: str, payload: dict, api_key: str, output_path: Path) -> None:
    last_error = ""
    for attempt in range(1, 6):
        try:
            with httpx.Client(timeout=600, headers={"Connection": "close"}) as client:
                response = client.post(endpoint, headers={"Authorization": f"Bearer {api_key}", "Connection": "close"}, json=payload)
            if response.is_success:
                _write_response_audio(response, output_path, api_key)
                if output_path.is_file() and output_path.stat().st_size > 0:
                    return
                last_error = "Media API returned an empty audio file"
            else:
                last_error = f"HTTP {response.status_code}: {response.text[:500]}"
                if response.status_code not in {429, 500, 502, 503, 504}:
                    break
        except httpx.HTTPError as exc:
            last_error = str(exc)
        if attempt < 5:
            time.sleep(min(3 * (2 ** (attempt - 1)), 30))
    raise MediaGenerationError(f"Media API request failed after 5 attempts: {last_error}")


def _atempo_filters(ratio: float) -> str:
    filters: list[str] = []
    value = max(ratio, 0.01)
    while value > 2:
        filters.append("atempo=2")
        value /= 2
    while value < 0.5:
        filters.append("atempo=0.5")
        value /= 0.5
    filters.append(f"atempo={value:.6f}")
    return ",".join(filters)


def _timeline_clips(timeline: dict) -> list[dict]:
    clips = [{"text": beat.narration_text, "duration": beat.duration} for beat in narration_beats(timeline) if beat.duration >= 0.25]
    if not clips:
        raise MediaGenerationError("Timeline does not contain narration text to synthesize")
    return clips


def _media_duration(path: Path) -> float:
    result = subprocess.run([FFMPEG_BIN, "-hide_banner", "-i", str(path)], capture_output=True, text=True, timeout=60, check=False)
    import re
    match = re.search(r"Duration:\s*(\d{2}):(\d{2}):(\d{2}[.,]\d+)", result.stderr)
    if not match:
        raise MediaGenerationError("Could not determine generated audio duration")
    return int(match.group(1)) * 3600 + int(match.group(2)) * 60 + float(match.group(3).replace(",", "."))


def _cache_paths(cache_dir: Path, clip: dict, voice_id: str | None) -> tuple[Path, Path]:
    voice = voice_id or TTS_VOICE_ID
    cache_key = hashlib.sha256(f"{TTS_MODEL}|{TTS_VERSION}|{voice}|{clip['text']}".encode("utf-8")).hexdigest()
    legacy_key = hashlib.sha256(f"{TTS_MODEL}|{TTS_VERSION}|{voice}|{clip['duration']:.3f}|{clip['text']}".encode("utf-8")).hexdigest()
    return cache_dir / f"{cache_key}.mp3", cache_dir / f"{legacy_key}.mp3"


def synthesize_voiceover(
    timeline: dict,
    api_key: str,
    output_dir: Path,
    voice_id: str | None = None,
    timing_mode: str = "natural",
    min_tempo: float = 0.90,
    max_tempo: float = 1.10,
) -> VoiceoverSynthesisResult:
    if not command_available(FFMPEG_BIN):
        raise MediaGenerationError("FFmpeg is required for automatic voiceover synthesis")
    if timing_mode not in {"natural", "bounded"}:
        raise MediaGenerationError("Voiceover timing mode must be natural or bounded")
    if not 0 < min_tempo <= max_tempo:
        raise MediaGenerationError("Voiceover tempo bounds are invalid")

    clips = _timeline_clips(timeline)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"auto-voiceover-{uuid.uuid4().hex}.m4a"
    cache_dir = output_dir / "tts-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="filmagent-tts-", dir=output_dir) as temp_dir:
        temp = Path(temp_dir)
        normalized_paths: list[Path] = []
        timing: list[dict] = []
        for index, clip in enumerate(clips, start=1):
            cached_path, legacy_path = _cache_paths(cache_dir, clip, voice_id)
            raw_path = cached_path if cached_path.is_file() and cached_path.stat().st_size else legacy_path
            if not raw_path.is_file() or raw_path.stat().st_size == 0:
                _request_audio(
                    TTS_ENDPOINT,
                    {
                        "model": TTS_MODEL,
                        "text": clip["text"],
                        "stream": False,
                        "voice_setting": {"voice_id": voice_id or TTS_VOICE_ID, "speed": 1.0, "vol": 1.0, "pitch": 0},
                        "audio_setting": {"format": "mp3", "sample_rate": 32000, "bitrate": 128000, "channel": 1},
                    },
                    api_key,
                    cached_path,
                )
                raw_path = cached_path
            source_duration = _media_duration(raw_path)
            planned_duration = clip["duration"]
            tempo_ratio = source_duration / planned_duration
            should_adjust = timing_mode == "bounded" and min_tempo <= tempo_ratio <= max_tempo
            delivery_duration = planned_duration if should_adjust else source_duration
            normalized_path = temp / f"voice-{index:03d}.wav"
            _run([
                FFMPEG_BIN, "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw_path),
                "-filter:a", _atempo_filters(tempo_ratio) if should_adjust else "anull",
                "-t", f"{delivery_duration:.3f}", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(normalized_path),
            ])
            normalized_paths.append(normalized_path)
            timing.append({
                "text": clip["text"],
                "source_duration_seconds": round(source_duration, 3),
                "delivery_duration_seconds": round(delivery_duration, 3),
                "planned_duration_seconds": round(planned_duration, 3),
                "tempo_ratio": round(tempo_ratio if should_adjust else 1.0, 3),
            })
        concat_path = temp / "concat.txt"
        concat_path.write_text("\n".join(f"file '{path.resolve().as_posix()}'" for path in normalized_paths), encoding="utf-8")
        _run([FFMPEG_BIN, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_path), "-c:a", "aac", "-b:a", "192k", str(output_path)])
    return VoiceoverSynthesisResult(output_path, round(sum(item["delivery_duration_seconds"] for item in timing), 3), timing)


def synthesize_aligned_voiceover(timeline: dict, api_key: str, output_dir: Path, voice_id: str | None = None) -> tuple[Path, float]:
    result = synthesize_voiceover(timeline, api_key, output_dir, voice_id, timing_mode="natural")
    return result.audio_path, result.duration_seconds


def generate_matched_music(prompt: str, duration_seconds: float, api_key: str, output_dir: Path) -> tuple[Path, float]:
    if not command_available(FFMPEG_BIN):
        raise MediaGenerationError("FFmpeg is required for background music alignment")
    output_dir.mkdir(parents=True, exist_ok=True)
    target_duration = max(1.0, duration_seconds)
    output_path = output_dir / f"auto-music-{uuid.uuid4().hex}.m4a"
    with tempfile.TemporaryDirectory(prefix="filmagent-music-", dir=output_dir) as temp_dir:
        raw_path = Path(temp_dir) / "generated-music.bin"
        _request_audio(
            MUSIC_ENDPOINT,
            {
                "model": MUSIC_MODEL,
                "prompt": prompt,
                "is_instrumental": True,
                "stream": False,
                "output_format": "url",
                "audio_setting": {"format": "mp3", "sample_rate": 44100, "bitrate": 256000},
                "aigc_watermark": False,
            },
            api_key,
            raw_path,
        )
        _run([
            FFMPEG_BIN, "-hide_banner", "-loglevel", "error", "-y", "-stream_loop", "-1", "-i", str(raw_path),
            "-t", f"{target_duration:.3f}", "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "160k", str(output_path),
        ])
    return output_path, round(target_duration, 3)

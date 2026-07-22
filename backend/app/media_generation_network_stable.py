from __future__ import annotations

import json

from . import media_generation_anchors as _anchors
from . import media_generation_network as _network
from .media_generation_revised import MediaGenerationError, VoiceoverSynthesisResult, generate_matched_music


command_available = _anchors.command_available
_media_duration = _anchors._media_duration
_run = _anchors._run
_request_audio = _network._request_audio
_atempo_filters = _anchors._atempo_filters
_timeline_clips = _anchors._timeline_clips


def _sync_overrides() -> tuple:
    original = (_anchors._impl.command_available, _anchors._impl._media_duration, _anchors._impl._run, _anchors._impl._request_audio)
    _anchors._impl.command_available = command_available
    _anchors._impl._media_duration = _media_duration
    _anchors._impl._run = _run
    _anchors._impl._request_audio = _request_audio
    return original


def _restore_overrides(original: tuple) -> None:
    _anchors._impl.command_available, _anchors._impl._media_duration, _anchors._impl._run, _anchors._impl._request_audio = original


def synthesize_voiceover(*args, **kwargs) -> VoiceoverSynthesisResult:
    original = _sync_overrides()
    try:
        return _anchors.synthesize_voiceover(*args, **kwargs)
    finally:
        _restore_overrides(original)


def synthesize_aligned_voiceover(timeline, api_key, output_dir, voice_id=None):
    result = synthesize_voiceover(timeline, api_key, output_dir, voice_id, timing_mode="natural")
    result.audio_path.with_suffix(".timing.json").write_text(
        json.dumps({"mode": "natural", "beats": result.timing}, ensure_ascii=False),
        encoding="utf-8",
    )
    return result.audio_path, result.duration_seconds

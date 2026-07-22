from __future__ import annotations

import json

from . import media_generation_revised as _impl
from .media_generation_revised import MediaGenerationError, VoiceoverSynthesisResult, generate_matched_music


def _sync_test_overrides() -> tuple:
    original = (_impl.command_available, _impl._media_duration, _impl._run, _impl._request_audio)
    _impl.command_available = command_available
    _impl._media_duration = _media_duration
    _impl._run = _run
    _impl._request_audio = _request_audio
    return original


def _restore_test_overrides(original: tuple) -> None:
    _impl.command_available, _impl._media_duration, _impl._run, _impl._request_audio = original


def synthesize_voiceover(*args, **kwargs) -> VoiceoverSynthesisResult:
    original = _sync_test_overrides()
    try:
        return _impl.synthesize_voiceover(*args, **kwargs)
    finally:
        _restore_test_overrides(original)


def synthesize_aligned_voiceover(timeline, api_key, output_dir, voice_id=None):
    """Generate natural-pace narration and persist its per-beat delivery clock."""
    result = synthesize_voiceover(timeline, api_key, output_dir, voice_id, timing_mode="natural")
    result.audio_path.with_suffix(".timing.json").write_text(
        json.dumps({"mode": "natural", "beats": result.timing}, ensure_ascii=False),
        encoding="utf-8",
    )
    return result.audio_path, result.duration_seconds


# Keep the existing module's test and helper surface available.
command_available = _impl.command_available
_media_duration = _impl._media_duration
_run = _impl._run
_request_audio = _impl._request_audio
_atempo_filters = _impl._atempo_filters
_timeline_clips = _impl._timeline_clips

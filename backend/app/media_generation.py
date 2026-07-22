from __future__ import annotations

import json

from . import media_generation_anchors as _anchors
from . import media_generation_network as _network
from . import media_response_parser_v2 as _parser
from .media_generation_revised import MediaGenerationError, VoiceoverSynthesisResult


command_available = _anchors.command_available
_media_duration = _anchors._media_duration
_run = _anchors._run
_request_audio = _network._request_audio
_atempo_filters = _anchors._atempo_filters
_timeline_clips = _anchors._timeline_clips


def _sync_overrides() -> tuple:
    implementation = _anchors._impl
    original = (implementation.command_available, implementation._media_duration, implementation._run, implementation._request_audio, implementation._write_response_audio)
    implementation.command_available = command_available
    implementation._media_duration = _media_duration
    implementation._run = _run
    implementation._request_audio = _request_audio
    implementation._write_response_audio = _parser.write_response_audio
    return original


def _restore_overrides(original: tuple) -> None:
    implementation = _anchors._impl
    implementation.command_available, implementation._media_duration, implementation._run, implementation._request_audio, implementation._write_response_audio = original


def synthesize_voiceover(*args, **kwargs) -> VoiceoverSynthesisResult:
    original = _sync_overrides()
    try:
        return _anchors.synthesize_voiceover(*args, **kwargs)
    finally:
        _restore_overrides(original)


def synthesize_aligned_voiceover(timeline, api_key, output_dir, voice_id=None, progress_callback=None):
    result = synthesize_voiceover(timeline, api_key, output_dir, voice_id, timing_mode="natural", progress_callback=progress_callback)
    result.audio_path.with_suffix(".timing.json").write_text(
        json.dumps({"mode": "natural", "beats": result.timing}, ensure_ascii=False),
        encoding="utf-8",
    )
    return result.audio_path, result.duration_seconds


def generate_matched_music(*args, **kwargs):
    original = _sync_overrides()
    try:
        return _anchors._impl.generate_matched_music(*args, **kwargs)
    finally:
        _restore_overrides(original)
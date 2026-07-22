from __future__ import annotations

from . import media_generation_anchors as _impl
from .media_generation_anchors import MediaGenerationError, VoiceoverSynthesisResult, generate_matched_music


def _sync_test_overrides() -> tuple:
    original = (_impl._impl.command_available, _impl._impl._media_duration, _impl._impl._run, _impl._impl._request_audio)
    _impl._impl.command_available = command_available
    _impl._impl._media_duration = _media_duration
    _impl._impl._run = _run
    _impl._impl._request_audio = _request_audio
    return original


def _restore_test_overrides(original: tuple) -> None:
    _impl._impl.command_available, _impl._impl._media_duration, _impl._impl._run, _impl._impl._request_audio = original


def synthesize_voiceover(*args, **kwargs) -> VoiceoverSynthesisResult:
    original = _sync_test_overrides()
    try:
        return _impl.synthesize_voiceover(*args, **kwargs)
    finally:
        _restore_test_overrides(original)


def synthesize_aligned_voiceover(timeline, api_key, output_dir, voice_id=None):
    original = _sync_test_overrides()
    try:
        return _impl.synthesize_aligned_voiceover(timeline, api_key, output_dir, voice_id)
    finally:
        _restore_test_overrides(original)


command_available = _impl.command_available
_media_duration = _impl._media_duration
_run = _impl._run
_request_audio = _impl._request_audio
_atempo_filters = _impl._atempo_filters
_timeline_clips = _impl._timeline_clips

from __future__ import annotations

from . import media_generation_anchor_final as _base
from . import media_generation_network as _network


MediaGenerationError = _base.MediaGenerationError
VoiceoverSynthesisResult = _base.VoiceoverSynthesisResult
generate_matched_music = _base.generate_matched_music
command_available = _base.command_available
_media_duration = _base._media_duration
_run = _base._run
_atempo_filters = _base._atempo_filters
_timeline_clips = _base._timeline_clips


def _request_audio(endpoint, payload, api_key, output_path):
    return _network._request_audio(endpoint, payload, api_key, output_path)


def synthesize_voiceover(*args, **kwargs):
    original = _base._impl._impl._request_audio
    _base._impl._impl._request_audio = _request_audio
    try:
        return _base.synthesize_voiceover(*args, **kwargs)
    finally:
        _base._impl._impl._request_audio = original


def synthesize_aligned_voiceover(timeline, api_key, output_dir, voice_id=None):
    original = _base._impl._impl._request_audio
    _base._impl._impl._request_audio = _request_audio
    try:
        return _base.synthesize_aligned_voiceover(timeline, api_key, output_dir, voice_id)
    finally:
        _base._impl._impl._request_audio = original

from __future__ import annotations

from . import media_generation_network_stable as _base
from . import media_response_parser as _parser


MediaGenerationError = _base.MediaGenerationError
VoiceoverSynthesisResult = _base.VoiceoverSynthesisResult
generate_matched_music = _base.generate_matched_music
command_available = _base.command_available
_media_duration = _base._media_duration
_run = _base._run
_request_audio = _base._request_audio
_atempo_filters = _base._atempo_filters
_timeline_clips = _base._timeline_clips


def synthesize_voiceover(*args, **kwargs):
    original = _base._anchors._impl._write_response_audio
    _base._anchors._impl._write_response_audio = _parser.write_response_audio
    try:
        return _base.synthesize_voiceover(*args, **kwargs)
    finally:
        _base._anchors._impl._write_response_audio = original


def synthesize_aligned_voiceover(*args, **kwargs):
    original = _base._anchors._impl._write_response_audio
    _base._anchors._impl._write_response_audio = _parser.write_response_audio
    try:
        return _base.synthesize_aligned_voiceover(*args, **kwargs)
    finally:
        _base._anchors._impl._write_response_audio = original

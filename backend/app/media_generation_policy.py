from __future__ import annotations

import json

from .media_generation_revised import *  # noqa: F403
from .media_generation_revised import synthesize_voiceover


def synthesize_aligned_voiceover(timeline, api_key, output_dir, voice_id=None):
    """Compatibility entrypoint: natural pace is now the default delivery mode."""
    result = synthesize_voiceover(timeline, api_key, output_dir, voice_id, timing_mode="natural")
    timing_path = result.audio_path.with_suffix(".timing.json")
    timing_path.write_text(json.dumps({"mode": "natural", "beats": result.timing}, ensure_ascii=False), encoding="utf-8")
    return result.audio_path, result.duration_seconds

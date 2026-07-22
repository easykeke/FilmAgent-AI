from __future__ import annotations

import json
from pathlib import Path

from .rendering_revised import *  # noqa: F403
from .rendering_revised import render_final_video as _render_final_video


def _delivery_timing_for(voiceover_path: Path | None):
    if not voiceover_path:
        return None
    timing_path = voiceover_path.with_suffix(".timing.json")
    if not timing_path.is_file():
        return None
    try:
        payload = json.loads(timing_path.read_text(encoding="utf-8"))
        beats = payload.get("beats")
        return beats if isinstance(beats, list) else None
    except (OSError, json.JSONDecodeError):
        return None


def render_final_video(*args, **kwargs):
    voiceover_path = kwargs.get("voiceover_path")
    kwargs.setdefault("delivery_timing", _delivery_timing_for(voiceover_path))
    return _render_final_video(*args, **kwargs)

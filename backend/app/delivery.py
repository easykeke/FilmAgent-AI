from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class DeliveryBeat:
    source_start: float
    source_end: float
    narration_text: str
    section: str
    audio_mode: str = "narration"
    original_audio_caption: str = ""
    delivery_duration_seconds: float | None = None
    spoken_duration_seconds: float | None = None
    pause_after_seconds: float = 0.0

    @property
    def duration(self) -> float:
        return self.delivery_duration_seconds if self.delivery_duration_seconds is not None else self.source_end - self.source_start

    @property
    def subtitle_duration(self) -> float:
        return self.spoken_duration_seconds if self.spoken_duration_seconds is not None else self.duration

    @property
    def subtitle_text(self) -> str:
        if self.audio_mode == "original_anchor":
            return self.original_audio_caption or self.narration_text
        return self.narration_text if self.audio_mode == "narration" else ""


_SENTENCE_BOUNDARY = re.compile(r"(?<=[。！？!?])\s*")
_AUDIO_MODES = {"narration", "original_anchor", "music_only"}


def _sentence_chunks(text: str) -> list[str]:
    """Keep every complete sentence together for speech and subtitles."""
    return [item.strip() for item in _SENTENCE_BOUNDARY.split(text.strip()) if item.strip()]

def narration_beats(timeline: dict, delivery_timing: list[dict] | None = None) -> list[DeliveryBeat]:
    beats: list[DeliveryBeat] = []
    for clip in sorted(timeline.get("clips", []), key=lambda item: (int(item.get("order", 0)), float(item.get("start_seconds", 0)))):
        start = float(clip.get("start_seconds", 0))
        end = float(clip.get("end_seconds", 0))
        if end - start < 0.25:
            continue
        mode = str(clip.get("audio_mode") or "narration")
        if mode not in _AUDIO_MODES:
            mode = "narration"
        text = str(clip.get("narration_text") or "").strip()
        caption = str(clip.get("original_audio_caption") or "").strip()
        if mode == "narration":
            if not text:
                continue
            parts = _sentence_chunks(text)
            weights = [max(1, len(re.sub(r"\s", "", part))) for part in parts]
            total_weight = sum(weights)
            cursor = start
            for index, (part, weight) in enumerate(zip(parts, weights)):
                next_cursor = end if index == len(parts) - 1 else cursor + (end - start) * weight / total_weight
                beats.append(DeliveryBeat(round(cursor, 3), round(next_cursor, 3), part, str(clip.get("narration_section") or "解说"), mode))
                cursor = next_cursor
        else:
            beats.append(DeliveryBeat(round(start, 3), round(end, 3), text, str(clip.get("narration_section") or "原声"), mode, caption))

    narration_only = [beat for beat in beats if beat.audio_mode == "narration"]
    if delivery_timing is None:
        return beats
    if len(delivery_timing) != len(narration_only):
        raise ValueError("Voiceover timing does not match the selected timeline")
    timing_iter = iter(delivery_timing)
    timed_beats: list[DeliveryBeat] = []
    for beat in beats:
        if beat.audio_mode != "narration":
            timed_beats.append(beat)
            continue
        timing = next(timing_iter)
        if str(timing.get("text") or "").strip() != beat.narration_text:
            raise ValueError("Voiceover timing does not match the selected timeline")
        duration = float(timing.get("delivery_duration_seconds", 0))
        if duration <= 0:
            raise ValueError("Voiceover timing contains an invalid beat duration")
        # A provider can emit a valid but sub-frame TTS fragment for source noise.
        # Keep the already-synthesized track renderable without stretching speech.
        duration = max(0.25, duration)
        pause_after = max(0.0, float(timing.get("pause_after_seconds") or 0.0))
        pause_after = min(pause_after, max(0.0, duration - 0.25))
        spoken_duration = timing.get("speech_duration_seconds")
        spoken_duration = duration - pause_after if spoken_duration is None else float(spoken_duration)
        spoken_duration = min(max(0.25, spoken_duration), duration)
        timed_beats.append(DeliveryBeat(
            beat.source_start,
            beat.source_end,
            beat.narration_text,
            beat.section,
            beat.audio_mode,
            beat.original_audio_caption,
            round(duration, 3),
            round(spoken_duration, 3),
            round(pause_after, 3),
        ))
    return timed_beats


def visual_cuts(beats: list[DeliveryBeat], max_duration: float = 3.4) -> list[DeliveryBeat]:
    cuts: list[DeliveryBeat] = []
    for beat in beats:
        cursor = beat.source_start
        source_duration = beat.source_end - beat.source_start
        while cursor < beat.source_end - 0.05:
            end = min(beat.source_end, cursor + max_duration)
            source_share = (end - cursor) / source_duration
            cuts.append(DeliveryBeat(
                round(cursor, 3), round(end, 3), beat.narration_text, beat.section,
                beat.audio_mode, beat.original_audio_caption, round(beat.duration * source_share, 3),
            ))
            cursor = end
    return cuts

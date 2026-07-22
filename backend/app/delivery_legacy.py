from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class DeliveryBeat:
    source_start: float
    source_end: float
    narration_text: str
    section: str

    @property
    def duration(self) -> float:
        return self.source_end - self.source_start


_SENTENCE_BOUNDARY = re.compile(r"(?<=[。！？!?；;])\s*")


def _sentence_chunks(text: str, max_chars: int = 28) -> list[str]:
    sentences = [item.strip() for item in _SENTENCE_BOUNDARY.split(text.strip()) if item.strip()]
    chunks: list[str] = []
    for sentence in sentences or [text.strip()]:
        while len(sentence) > max_chars:
            split_at = max(sentence.rfind("，", 0, max_chars + 1), sentence.rfind(",", 0, max_chars + 1), sentence.rfind(" ", 0, max_chars + 1))
            split_at = split_at if split_at >= max_chars // 2 else max_chars
            chunks.append(sentence[:split_at].strip())
            sentence = sentence[split_at:].strip(" ，,")
        if sentence:
            chunks.append(sentence)
    return chunks


def narration_beats(timeline: dict) -> list[DeliveryBeat]:
    beats: list[DeliveryBeat] = []
    for clip in sorted(timeline.get("clips", []), key=lambda item: (int(item.get("order", 0)), float(item.get("start_seconds", 0)))):
        start = float(clip.get("start_seconds", 0))
        end = float(clip.get("end_seconds", 0))
        text = str(clip.get("narration_text") or clip.get("narration_section") or "").strip()
        if end - start < 0.25 or not text:
            continue
        parts = _sentence_chunks(text)
        weights = [max(1, len(re.sub(r"\s", "", part))) for part in parts]
        total_weight = sum(weights)
        cursor = start
        for index, (part, weight) in enumerate(zip(parts, weights)):
            next_cursor = end if index == len(parts) - 1 else cursor + (end - start) * weight / total_weight
            beats.append(DeliveryBeat(round(cursor, 3), round(next_cursor, 3), part, str(clip.get("narration_section") or "解说")))
            cursor = next_cursor
    return beats


def visual_cuts(beats: list[DeliveryBeat], max_duration: float = 3.4) -> list[DeliveryBeat]:
    cuts: list[DeliveryBeat] = []
    for beat in beats:
        cursor = beat.source_start
        while cursor < beat.source_end - 0.05:
            end = min(beat.source_end, cursor + max_duration)
            cuts.append(DeliveryBeat(round(cursor, 3), round(end, 3), beat.narration_text, beat.section))
            cursor = end
    return cuts
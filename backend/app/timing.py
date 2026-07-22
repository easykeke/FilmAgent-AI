from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Iterable


# Chinese commentary usually remains clear around 3.8-4.8 spoken characters per
# second. The midpoint is used for planning only; generated audio remains the
# final authority for delivery timing.
MIN_CHARS_PER_SECOND = 3.8
TARGET_CHARS_PER_SECOND = 4.3
MAX_CHARS_PER_SECOND = 4.8


def spoken_character_count(text: str) -> int:
    return len(re.sub(r"[^\w\u4e00-\u9fff]", "", text, flags=re.UNICODE))


def estimate_narration_seconds(text: str, chars_per_second: float = TARGET_CHARS_PER_SECOND) -> int:
    return max(1, round(spoken_character_count(text) / chars_per_second))


@dataclass(frozen=True)
class NarrationTimingAssessment:
    target_duration_seconds: float
    spoken_characters: int
    characters_per_second: float
    recommended_duration_seconds: float
    natural_duration_min_seconds: float
    natural_duration_max_seconds: float
    status: str
    message: str

    def as_dict(self) -> dict:
        return asdict(self)


def assess_narration_timing(texts: Iterable[str], target_duration_seconds: float) -> NarrationTimingAssessment:
    characters = sum(spoken_character_count(text) for text in texts)
    target = max(0.1, float(target_duration_seconds))
    density = characters / target
    recommended = characters / TARGET_CHARS_PER_SECOND
    natural_min = characters / MAX_CHARS_PER_SECOND
    natural_max = characters / MIN_CHARS_PER_SECOND
    if density < MIN_CHARS_PER_SECOND:
        status = "too_sparse"
        message = "The script is too short for the requested duration. Expand the narration or accept a shorter natural-pace delivery."
    elif density > MAX_CHARS_PER_SECOND:
        status = "too_dense"
        message = "The script is too dense for the requested duration. Condense the narration or accept a longer natural-pace delivery."
    else:
        status = "balanced"
        message = "The script density is suitable for natural commentary pacing."
    return NarrationTimingAssessment(
        target_duration_seconds=round(target, 3),
        spoken_characters=characters,
        characters_per_second=round(density, 3),
        recommended_duration_seconds=round(recommended, 3),
        natural_duration_min_seconds=round(natural_min, 3),
        natural_duration_max_seconds=round(natural_max, 3),
        status=status,
        message=message,
    )

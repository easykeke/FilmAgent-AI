from __future__ import annotations

from dataclasses import dataclass

from . import video_legacy as legacy


VideoMetadata = legacy.VideoMetadata


@dataclass(frozen=True)
class ClipSpec:
    start_seconds: float
    end_seconds: float
    label: str
    delivery_duration_seconds: float | None = None

    @property
    def delivery_duration(self) -> float:
        return self.delivery_duration_seconds if self.delivery_duration_seconds is not None else self.end_seconds - self.start_seconds


class RoughCutError(legacy.RoughCutError):
    pass


command_available = legacy.command_available
inspect_video = legacy.inspect_video
clip_specs_from_matches = legacy.clip_specs_from_matches


def render_rough_cut(source_path, clips, title):
    try:
        return legacy.render_rough_cut(source_path, clips, title)
    except legacy.RoughCutError as exc:
        raise RoughCutError(str(exc)) from exc

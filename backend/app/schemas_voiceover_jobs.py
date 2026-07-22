from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class VoiceoverGenerationJobResponse(BaseModel):
    id: str
    timeline_version_id: str
    status: Literal["queued", "processing", "completed", "failed"]
    voiceover_asset_id: str | None
    error_message: str | None
    progress: dict[str, int | str] = Field(default_factory=dict)
    created_at: datetime | None
    completed_at: datetime | None
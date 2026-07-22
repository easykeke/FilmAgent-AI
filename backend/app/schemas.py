from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class SubtitleInput(BaseModel):
    raw_srt: str = Field(min_length=1, max_length=2_000_000)
    language: str = Field(default="zh-CN", max_length=16)


class SubtitleSegment(BaseModel):
    index: int
    start_seconds: float
    end_seconds: float
    text: str


class SettingsUpdate(BaseModel):
    llm_base_url: str = Field(min_length=8, max_length=512)
    llm_model: str = Field(min_length=1, max_length=128)
    api_key: str | None = Field(default=None, max_length=2048)
    temperature: float = Field(default=0.4, ge=0, le=2)


class SettingsResponse(BaseModel):
    llm_base_url: str
    llm_model: str
    api_key_configured: bool
    temperature: float
    development_template_allowed: bool


class WorkflowRunResponse(BaseModel):
    id: str
    status: str
    step: str
    generation_mode: str
    error_message: str | None
    created_at: datetime | None
    completed_at: datetime | None


class ProjectSummary(BaseModel):
    id: str
    title: str
    status: str
    original_filename: str | None
    duration_seconds: float | None
    created_at: datetime | None


class RoughCutResponse(BaseModel):
    id: str
    status: str
    output_filename: str | None
    duration_seconds: float | None
    clip_count: int
    error_message: str | None
    created_at: datetime | None
    completed_at: datetime | None
    download_url: str | None = None


class ScriptParagraph(BaseModel):
    section: str = Field(min_length=1, max_length=120)
    estimated_seconds: int = Field(ge=1, le=3600)
    narration: str = Field(min_length=1, max_length=10_000)
    source_times: list[float] = Field(default_factory=list)


class ScriptPayload(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    estimated_duration_minutes: float = Field(default=12, ge=0.1, le=240)
    paragraphs: list[ScriptParagraph] = Field(min_length=1, max_length=500)


class ScriptVersionResponse(BaseModel):
    id: str
    version_number: int
    title: str
    content: ScriptPayload
    status: str
    created_at: datetime | None


class TimelineClip(BaseModel):
    id: str | None = None
    order: int = Field(ge=1, le=2000)
    start_seconds: float = Field(ge=0)
    end_seconds: float = Field(gt=0)
    narration_section: str = Field(default="", max_length=120)
    narration_text: str = Field(default="", max_length=10_000)
    purpose: str = Field(default="", max_length=1000)
    audio_mode: Literal["narration", "original_anchor", "music_only"] = "narration"
    original_audio_caption: str = Field(default="", max_length=10_000)


class TimelinePayload(BaseModel):
    title: str = Field(default="自动剪辑时间线", min_length=1, max_length=255)
    clips: list[TimelineClip] = Field(min_length=1, max_length=2000)


class TimelineVersionResponse(BaseModel):
    id: str
    version_number: int
    script_version_id: str | None
    timeline: TimelinePayload
    status: str
    created_at: datetime | None


class SubtitleStyle(BaseModel):
    enabled: bool = True
    font_size: int = Field(default=24, ge=12, le=72)
    font_color: str = Field(default="FFFFFF", pattern=r"^[0-9A-Fa-f]{6}$")
    outline_color: str = Field(default="111111", pattern=r"^[0-9A-Fa-f]{6}$")
    outline_width: int = Field(default=2, ge=0, le=8)
    bottom_margin: int = Field(default=48, ge=0, le=400)


class WorkspaceUpdate(BaseModel):
    phase: Literal["ingest", "analysis", "script", "timeline", "voiceover", "review", "delivery"] | None = None
    target_duration_seconds: int | None = Field(default=None, ge=8, le=14_400)
    output_aspect_ratio: Literal["9:16", "16:9", "1:1"] | None = None
    subtitle_style: SubtitleStyle | None = None
    review: dict[str, bool] | None = None


class VoiceoverResponse(BaseModel):
    id: str
    source: str
    original_filename: str
    duration_seconds: float | None
    created_at: datetime | None
    download_url: str


class VoiceoverGenerationRequest(BaseModel):
    timeline_version_id: str | None = None
    voice_id: str | None = Field(default=None, max_length=128)


class MusicGenerationRequest(BaseModel):
    timeline_version_id: str | None = None
    prompt: str = Field(default="Cinematic instrumental background music, restrained, no vocals, supports Chinese commentary", min_length=3, max_length=1000)


class MusicAssetResponse(BaseModel):
    id: str
    source: str
    original_filename: str
    duration_seconds: float | None
    prompt: str | None
    created_at: datetime | None
    download_url: str


class RenderRequest(BaseModel):
    timeline_version_id: str | None = None
    voiceover_asset_id: str | None = None
    music_asset_id: str | None = None
    music_volume: float = Field(default=0.16, ge=0, le=1)
    include_subtitles: bool = True
    mask_source_subtitles: bool = True
    output_name: str | None = Field(default=None, max_length=120)


class RenderJobResponse(BaseModel):
    id: str
    kind: str
    status: str
    output_filename: str | None
    duration_seconds: float | None
    error_message: str | None
    created_at: datetime | None
    completed_at: datetime | None
    download_url: str | None = None
    subtitle_download_url: str | None = None


class ProjectWorkspaceResponse(BaseModel):
    phase: str
    target_duration_seconds: int
    output_aspect_ratio: str
    subtitle_style: SubtitleStyle
    review: dict[str, bool]
    scripts: list[ScriptVersionResponse]
    timelines: list[TimelineVersionResponse]
    voiceovers: list[VoiceoverResponse]
    music_assets: list[MusicAssetResponse]
    renders: list[RenderJobResponse]


class ProjectDetail(ProjectSummary):
    mime_type: str | None
    width: int | None
    height: int | None
    has_video: bool
    source_url: str | None = None
    subtitle: list[SubtitleSegment] | None = None
    production_package: dict[str, Any] | None = None
    latest_run: WorkflowRunResponse | None = None
    latest_rough_cut: RoughCutResponse | None = None
    workspace: ProjectWorkspaceResponse | None = None


class GenerateResponse(BaseModel):
    project_id: str
    run: WorkflowRunResponse
    production_package: dict[str, Any] | None = None


class HealthResponse(BaseModel):
    status: str
    ffprobe_available: bool
    ffmpeg_available: bool
    database: str


class ScenePoint(BaseModel):
    index: int
    start_seconds: float
    end_seconds: float | None = None
    score: float | None = None


class SceneIndexResponse(BaseModel):
    id: str
    threshold: float
    scenes: list[ScenePoint]
    created_at: datetime | None


class TranscriptionResponse(BaseModel):
    project_id: str
    language: str
    segment_count: int
    duration_seconds: float | None

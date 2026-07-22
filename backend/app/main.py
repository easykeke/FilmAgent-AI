from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import TypeVar

from cryptography.fernet import Fernet, InvalidToken
from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import (
    ADMIN_TOKEN,
    ALLOW_DEVELOPMENT_TEMPLATE,
    DEFAULT_LLM_BASE_URL,
    DEFAULT_LLM_MODEL,
    FFMPEG_BIN,
    FFPROBE_BIN,
    MAX_UPLOAD_BYTES,
    MOSS_API_KEY,
    RENDER_DIR,
    SETTINGS_ENCRYPTION_KEY,
    UPLOAD_DIR,
)
from .database import get_db, init_db
from .llm import LLMConfiguration, OpenAICompatibleClient
from .models import (
    AppSettings,
    ProductionPackage,
    Project,
    ProjectWorkspace,
    MusicAsset,
    RenderJob,
    RoughCut,
    ScriptVersion,
    SceneIndex,
    Subtitle,
    TimelineVersion,
    VoiceoverAsset,
    WorkflowRun,
)
from .media_generation import MediaGenerationError, generate_matched_music, synthesize_aligned_voiceover
from .rendering import render_final_video
from .remote_import import RemoteImportError, download_remote_video
from .schemas import (
    GenerateResponse,
    HealthResponse,
    ProjectDetail,
    ProjectSummary,
    ProjectWorkspaceResponse,
    RenderJobResponse,
    MusicAssetResponse,
    MusicGenerationRequest,
    VoiceoverGenerationRequest,
    RenderRequest,
    RoughCutResponse,
    ScriptPayload,
    ScriptVersionResponse,
    SceneIndexResponse,
    TranscriptionResponse,
    SettingsResponse,
    SettingsUpdate,
    SubtitleInput,
    SubtitleStyle,
    TimelinePayload,
    TimelineVersionResponse,
    VoiceoverResponse,
    WorkspaceUpdate,
    WorkflowRunResponse,
)
from .subtitles import parse_srt
from .media_intelligence import TranscriptionError, detect_scene_boundaries, segments_to_srt, transcribe_video
from .video import RoughCutError, clip_specs_from_matches, command_available, inspect_video, render_rough_cut
from .analysis_quality import AnalysisQualityError, generate_story_analysis
from .workflow import run_workflow


app = FastAPI(title="FilmAgent AI", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DEFAULT_STYLE = SubtitleStyle().model_dump()
DEFAULT_REVIEW = {
    "facts_checked": False,
    "script_approved": False,
    "timeline_checked": False,
    "rights_confirmed": False,
    "delivery_approved": False,
}


@app.on_event("startup")
def startup() -> None:
    init_db()


def admin_guard(x_admin_token: str | None = Header(default=None)) -> None:
    if ADMIN_TOKEN and x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid administrator token")


def _fernet() -> Fernet | None:
    if not SETTINGS_ENCRYPTION_KEY:
        return None
    try:
        return Fernet(SETTINGS_ENCRYPTION_KEY.encode())
    except (ValueError, TypeError) as exc:
        raise RuntimeError("SETTINGS_ENCRYPTION_KEY must be a valid Fernet key") from exc


def _encrypt(value: str) -> str:
    cipher = _fernet()
    if not cipher:
        raise HTTPException(status_code=500, detail="SETTINGS_ENCRYPTION_KEY is required before storing an API key")
    return cipher.encrypt(value.encode()).decode()


def _decrypt(value: str | None) -> str | None:
    if not value:
        return None
    cipher = _fernet()
    if not cipher:
        return None
    try:
        return cipher.decrypt(value.encode()).decode()
    except InvalidToken:
        return None


def _settings(db: Session) -> AppSettings:
    settings = db.get(AppSettings, 1)
    if settings is None:
        settings = AppSettings(id=1, llm_base_url=DEFAULT_LLM_BASE_URL, llm_model=DEFAULT_LLM_MODEL, temperature="0.4")
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings


def _ensure_workspace(db: Session, project_id: str) -> ProjectWorkspace:
    workspace = db.get(ProjectWorkspace, project_id)
    if workspace is None:
        workspace = ProjectWorkspace(
            project_id=project_id,
            subtitle_style_json=json.dumps(DEFAULT_STYLE),
            review_json=json.dumps(DEFAULT_REVIEW),
        )
        db.add(workspace)
        db.flush()
    return workspace


def _settings_response(settings: AppSettings) -> SettingsResponse:
    return SettingsResponse(
        llm_base_url=settings.llm_base_url,
        llm_model=settings.llm_model,
        api_key_configured=bool(settings.encrypted_api_key),
        temperature=float(settings.temperature),
        development_template_allowed=ALLOW_DEVELOPMENT_TEMPLATE,
    )


def _run_response(run: WorkflowRun) -> WorkflowRunResponse:
    return WorkflowRunResponse(
        id=run.id,
        status=run.status,
        step=run.step,
        generation_mode=run.generation_mode,
        error_message=run.error_message,
        created_at=run.created_at,
        completed_at=run.completed_at,
    )


def _rough_cut_response(cut: RoughCut, project_id: str) -> RoughCutResponse:
    return RoughCutResponse(
        id=cut.id,
        status=cut.status,
        output_filename=cut.output_filename,
        duration_seconds=cut.duration_seconds,
        clip_count=cut.clip_count,
        error_message=cut.error_message,
        created_at=cut.created_at,
        completed_at=cut.completed_at,
        download_url=(f"/api/projects/{project_id}/rough-cuts/{cut.id}/download" if cut.status == "completed" and cut.output_path else None),
    )


def _script_response(script: ScriptVersion) -> ScriptVersionResponse:
    return ScriptVersionResponse(
        id=script.id,
        version_number=script.version_number,
        title=script.title,
        content=ScriptPayload(**json.loads(script.content_json)),
        status=script.status,
        created_at=script.created_at,
    )


def _timeline_response(timeline: TimelineVersion) -> TimelineVersionResponse:
    return TimelineVersionResponse(
        id=timeline.id,
        version_number=timeline.version_number,
        script_version_id=timeline.script_version_id,
        timeline=TimelinePayload(**json.loads(timeline.timeline_json)),
        status=timeline.status,
        created_at=timeline.created_at,
    )


def _voiceover_response(asset: VoiceoverAsset, project_id: str) -> VoiceoverResponse:
    return VoiceoverResponse(
        id=asset.id,
        source=asset.source,
        original_filename=asset.original_filename,
        duration_seconds=asset.duration_seconds,
        created_at=asset.created_at,
        download_url=f"/api/projects/{project_id}/voiceovers/{asset.id}/download",
    )


def _music_asset_response(asset: MusicAsset, project_id: str) -> MusicAssetResponse:
    return MusicAssetResponse(
        id=asset.id,
        source=asset.source,
        original_filename=asset.original_filename,
        duration_seconds=asset.duration_seconds,
        prompt=asset.prompt,
        created_at=asset.created_at,
        download_url=f"/api/projects/{project_id}/music/{asset.id}/download",
    )


def _render_response(render: RenderJob, project_id: str) -> RenderJobResponse:
    base = f"/api/projects/{project_id}/renders/{render.id}"
    return RenderJobResponse(
        id=render.id,
        kind=render.kind,
        status=render.status,
        output_filename=render.output_filename,
        duration_seconds=render.duration_seconds,
        error_message=render.error_message,
        created_at=render.created_at,
        completed_at=render.completed_at,
        download_url=f"{base}/download" if render.status == "completed" and render.output_path else None,
        subtitle_download_url=f"{base}/subtitles" if render.status == "completed" and render.subtitle_path else None,
    )


def _workspace_response(db: Session, project_id: str) -> ProjectWorkspaceResponse:
    workspace = _ensure_workspace(db, project_id)
    scripts = db.scalars(select(ScriptVersion).where(ScriptVersion.project_id == project_id).order_by(ScriptVersion.version_number.desc())).all()
    timelines = db.scalars(select(TimelineVersion).where(TimelineVersion.project_id == project_id).order_by(TimelineVersion.version_number.desc())).all()
    voiceovers = db.scalars(select(VoiceoverAsset).where(VoiceoverAsset.project_id == project_id).order_by(VoiceoverAsset.created_at.desc())).all()
    music_assets = db.scalars(select(MusicAsset).where(MusicAsset.project_id == project_id).order_by(MusicAsset.created_at.desc())).all()
    renders = db.scalars(select(RenderJob).where(RenderJob.project_id == project_id).order_by(RenderJob.created_at.desc())).all()
    style_data = {**DEFAULT_STYLE, **json.loads(workspace.subtitle_style_json or "{}")}
    review_data = {**DEFAULT_REVIEW, **json.loads(workspace.review_json or "{}")}
    return ProjectWorkspaceResponse(
        phase=workspace.phase,
        target_duration_seconds=workspace.target_duration_seconds,
        output_aspect_ratio=workspace.output_aspect_ratio,
        subtitle_style=SubtitleStyle(**style_data),
        review=review_data,
        scripts=[_script_response(item) for item in scripts],
        timelines=[_timeline_response(item) for item in timelines],
        voiceovers=[_voiceover_response(item, project_id) for item in voiceovers],
        music_assets=[_music_asset_response(item, project_id) for item in music_assets],
        renders=[_render_response(item, project_id) for item in renders],
    )


def _project_summary(project: Project) -> ProjectSummary:
    return ProjectSummary(
        id=project.id,
        title=project.title,
        status=project.status,
        original_filename=project.original_filename,
        duration_seconds=project.duration_seconds,
        created_at=project.created_at,
    )


def _get_project(db: Session, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _project_detail(db: Session, project: Project) -> ProjectDetail:
    subtitle = db.scalar(select(Subtitle).where(Subtitle.project_id == project.id))
    package = db.scalar(select(ProductionPackage).where(ProductionPackage.project_id == project.id).order_by(ProductionPackage.created_at.desc()))
    run = db.scalar(select(WorkflowRun).where(WorkflowRun.project_id == project.id).order_by(WorkflowRun.created_at.desc()))
    rough_cut = db.scalar(select(RoughCut).where(RoughCut.project_id == project.id).order_by(RoughCut.created_at.desc()))
    return ProjectDetail(
        **_project_summary(project).model_dump(),
        mime_type=project.mime_type,
        width=project.width,
        height=project.height,
        has_video=bool(project.video_path),
        source_url=project.source_url,
        subtitle=json.loads(subtitle.segments_json) if subtitle else None,
        production_package=json.loads(package.content_json) if package else None,
        latest_run=_run_response(run) if run else None,
        latest_rough_cut=_rough_cut_response(rough_cut, project.id) if rough_cut else None,
        workspace=_workspace_response(db, project.id),
    )


def _next_version(db: Session, model: type[ScriptVersion] | type[TimelineVersion], project_id: str) -> int:
    latest = db.scalar(select(func.max(model.version_number)).where(model.project_id == project_id))
    return int(latest or 0) + 1


def _timeline_from_package(package: dict, script: ScriptPayload) -> TimelinePayload:
    paragraphs = script.paragraphs
    by_section = {item.section: item for item in paragraphs}
    clips = []
    for index, match in enumerate(package.get("clip_matches", []), start=1):
        section = str(match.get("narration_section", ""))
        paragraph = by_section.get(section)
        clips.append({
            "id": str(uuid.uuid4()),
            "order": index,
            "start_seconds": match.get("start_seconds", 0),
            "end_seconds": match.get("end_seconds", 0),
            "narration_section": section,
            "narration_text": paragraph.narration if paragraph else "",
            "purpose": str(match.get("purpose", "")),
        })
    if not clips:
        for index, paragraph in enumerate(paragraphs, start=1):
            start = paragraph.source_times[0] if paragraph.source_times else float((index - 1) * 8)
            clips.append({
                "id": str(uuid.uuid4()),
                "order": index,
                "start_seconds": start,
                "end_seconds": start + min(max(paragraph.estimated_seconds, 3), 20),
                "narration_section": paragraph.section,
                "narration_text": paragraph.narration,
                "purpose": "Generated from narration paragraph",
            })
    return TimelinePayload(title="AI initial timeline", clips=clips)


async def _save_upload(upload: UploadFile, destination: Path, allowed_suffixes: set[str], max_bytes: int = MAX_UPLOAD_BYTES) -> None:
    suffix = Path(upload.filename or "upload").suffix.lower()
    if suffix not in allowed_suffixes:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {suffix or 'unknown'}")
    total = 0
    try:
        with destination.open("wb") as output:
            while chunk := await upload.read(1024 * 1024):
                total += len(chunk)
                if total > max_bytes:
                    raise HTTPException(status_code=413, detail="Uploaded file exceeds the size limit")
                output.write(chunk)
    except Exception:
        destination.unlink(missing_ok=True)
        raise


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        ffprobe_available=command_available(FFPROBE_BIN),
        ffmpeg_available=command_available(FFMPEG_BIN),
        database="connected",
    )


@app.get("/api/projects", response_model=list[ProjectSummary])
def list_projects(db: Session = Depends(get_db)) -> list[ProjectSummary]:
    projects = db.scalars(select(Project).order_by(Project.updated_at.desc())).all()
    return [_project_summary(project) for project in projects]


@app.post("/api/projects", response_model=ProjectDetail, status_code=status.HTTP_201_CREATED)
async def create_project(
    title: str = Form(..., min_length=1, max_length=255),
    rights_confirmed: bool = Form(...),
    video: UploadFile | None = File(default=None),
    video_url: str | None = Form(default=None, max_length=2048),
    subtitle_file: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
) -> ProjectDetail:
    if not rights_confirmed:
        raise HTTPException(status_code=400, detail="Rights confirmation is required")
    if video and video_url:
        raise HTTPException(status_code=400, detail="Choose either a local video file or one direct video URL")
    project = Project(title=title.strip(), status="waiting_for_subtitle", source_type="remote_url" if video_url else "local_upload")
    db.add(project)
    db.flush()
    _ensure_workspace(db, project.id)
    if video:
        suffix = Path(video.filename or "video.mp4").suffix.lower()
        target = UPLOAD_DIR / f"{project.id}{suffix}"
        await _save_upload(video, target, {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"})
        metadata = inspect_video(target)
        project.video_path = str(target)
        project.original_filename = Path(video.filename or "video").name
        project.mime_type = video.content_type
        project.duration_seconds = metadata.duration_seconds
        project.width = metadata.width
        project.height = metadata.height
    elif video_url:
        target_stem = UPLOAD_DIR / project.id
        try:
            target, filename, content_type = download_remote_video(video_url.strip(), target_stem)
        except RemoteImportError as exc:
            db.rollback()
            target_stem.with_suffix(".mp4").unlink(missing_ok=True)
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        metadata = inspect_video(target)
        project.video_path = str(target)
        project.source_url = video_url.strip()
        project.original_filename = filename
        project.mime_type = content_type
        project.duration_seconds = metadata.duration_seconds
        project.width = metadata.width
        project.height = metadata.height
    if subtitle_file:
        raw_srt = (await subtitle_file.read()).decode("utf-8-sig", errors="replace")
        segments = parse_srt(raw_srt)
        db.add(Subtitle(project_id=project.id, raw_srt=raw_srt, segments_json=json.dumps([item.model_dump() for item in segments], ensure_ascii=False)))
        project.status = "ready"
    db.commit()
    db.refresh(project)
    return _project_detail(db, project)


@app.get("/api/projects/{project_id}", response_model=ProjectDetail)
def get_project(project_id: str, db: Session = Depends(get_db)) -> ProjectDetail:
    return _project_detail(db, _get_project(db, project_id))


@app.post("/api/projects/{project_id}/subtitles", response_model=ProjectDetail)
def set_subtitle(project_id: str, payload: SubtitleInput, db: Session = Depends(get_db)) -> ProjectDetail:
    project = _get_project(db, project_id)
    try:
        segments = parse_srt(payload.raw_srt)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    subtitle = db.scalar(select(Subtitle).where(Subtitle.project_id == project.id))
    serialized = json.dumps([item.model_dump() for item in segments], ensure_ascii=False)
    if subtitle:
        subtitle.raw_srt = payload.raw_srt
        subtitle.segments_json = serialized
        subtitle.language = payload.language
    else:
        db.add(Subtitle(project_id=project.id, language=payload.language, raw_srt=payload.raw_srt, segments_json=serialized))
    project.status = "ready"
    _ensure_workspace(db, project.id).phase = "analysis"
    db.commit()
    return _project_detail(db, project)


@app.post("/api/projects/{project_id}/transcribe", response_model=TranscriptionResponse)
def transcribe_project(project_id: str, language: str = "auto", db: Session = Depends(get_db)) -> TranscriptionResponse:
    project = _get_project(db, project_id)
    if not project.video_path:
        raise HTTPException(status_code=400, detail="Upload a source video before transcription")
    if language not in {"auto", "zh", "en"}:
        raise HTTPException(status_code=400, detail="Language must be auto, zh, or en")
    asr_language = None if language == "auto" else language
    try:
        segments = transcribe_video(Path(project.video_path), language=asr_language)
    except (TranscriptionError, OSError) as exc:
        raise HTTPException(status_code=422, detail=f"Transcription could not be completed: {exc}") from exc
    raw_srt = segments_to_srt(segments)
    subtitle = db.scalar(select(Subtitle).where(Subtitle.project_id == project.id))
    payload = json.dumps([segment.model_dump() for segment in segments], ensure_ascii=False)
    if subtitle:
        subtitle.raw_srt, subtitle.segments_json, subtitle.language = raw_srt, payload, language
    else:
        db.add(Subtitle(project_id=project.id, language=language, raw_srt=raw_srt, segments_json=payload))
    project.status = "ready"
    _ensure_workspace(db, project.id).phase = "analysis"
    db.commit()
    return TranscriptionResponse(project_id=project.id, language=language, segment_count=len(segments), duration_seconds=project.duration_seconds)


@app.post("/api/projects/{project_id}/scene-index", response_model=SceneIndexResponse)
def create_scene_index(project_id: str, threshold: float = 0.35, db: Session = Depends(get_db)) -> SceneIndexResponse:
    project = _get_project(db, project_id)
    if not project.video_path:
        raise HTTPException(status_code=400, detail="Upload a source video before indexing scenes")
    if not 0.05 <= threshold <= 0.95:
        raise HTTPException(status_code=400, detail="Scene threshold must be between 0.05 and 0.95")
    try:
        scenes = detect_scene_boundaries(Path(project.video_path), project.duration_seconds, threshold=threshold)
    except (RoughCutError, OSError) as exc:
        raise HTTPException(status_code=422, detail=f"Scene detection could not be completed: {exc}") from exc
    index = SceneIndex(project_id=project.id, threshold=str(threshold), scenes_json=json.dumps(scenes))
    db.add(index)
    db.commit()
    db.refresh(index)
    return SceneIndexResponse(id=index.id, threshold=float(index.threshold), scenes=scenes, created_at=index.created_at)


@app.get("/api/projects/{project_id}/scene-index", response_model=SceneIndexResponse | None)
def get_scene_index(project_id: str, db: Session = Depends(get_db)) -> SceneIndexResponse | None:
    _get_project(db, project_id)
    index = db.scalar(select(SceneIndex).where(SceneIndex.project_id == project_id).order_by(SceneIndex.created_at.desc()))
    if not index:
        return None
    return SceneIndexResponse(id=index.id, threshold=float(index.threshold), scenes=json.loads(index.scenes_json), created_at=index.created_at)


@app.post("/api/projects/{project_id}/generate", response_model=GenerateResponse, status_code=status.HTTP_202_ACCEPTED)
def generate(project_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)) -> GenerateResponse:
    project = _get_project(db, project_id)
    subtitle = db.scalar(select(Subtitle).where(Subtitle.project_id == project.id))
    if not subtitle:
        raise HTTPException(status_code=400, detail="Add SRT subtitles before generating a production package")
    existing = db.scalar(
        select(WorkflowRun)
        .where(WorkflowRun.project_id == project.id, WorkflowRun.status.in_(("queued", "running")))
        .order_by(WorkflowRun.created_at.desc())
    )
    if existing:
        return GenerateResponse(project_id=project.id, run=_run_response(existing), production_package=None)
    settings = _settings(db)
    client = OpenAICompatibleClient(LLMConfiguration(settings.llm_base_url, settings.llm_model, _decrypt(settings.encrypted_api_key), float(settings.temperature)))
    run = WorkflowRun(project_id=project.id, status="running", step="story_analysis", generation_mode="llm" if client.configured else "development_template")
    project.status = "processing"
    db.add(run)
    db.commit()
    db.refresh(run)
    from .workflow_jobs import run_workflow_generation

    background_tasks.add_task(run_workflow_generation, run.id)
    return GenerateResponse(project_id=project.id, run=_run_response(run), production_package=None)

@app.post("/api/projects/{project_id}/analysis/repair", response_model=ProjectDetail)
def repair_analysis(project_id: str, db: Session = Depends(get_db)) -> ProjectDetail:
    """Repair missing analysis fields without creating script, timeline, or media work."""
    project = _get_project(db, project_id)
    subtitle = db.scalar(select(Subtitle).where(Subtitle.project_id == project.id))
    package_record = db.scalar(
        select(ProductionPackage)
        .where(ProductionPackage.project_id == project.id)
        .order_by(ProductionPackage.created_at.desc())
    )
    if not subtitle or not package_record:
        raise HTTPException(status_code=400, detail="Generate a production package before repairing its analysis")
    settings = _settings(db)
    client = OpenAICompatibleClient(
        LLMConfiguration(settings.llm_base_url, settings.llm_model, _decrypt(settings.encrypted_api_key), float(settings.temperature))
    )
    run = WorkflowRun(
        project_id=project.id,
        status="running",
        step="story_analysis_repair",
        generation_mode="llm" if client.configured else "development_template",
    )
    db.add(run)
    db.commit()
    try:
        segments = [SubtitleSegment(**item) for item in json.loads(subtitle.segments_json)]
        package = json.loads(package_record.content_json)
        package.update(generate_story_analysis(project.title, segments, client, ALLOW_DEVELOPMENT_TEMPLATE, package))
        db.add(
            ProductionPackage(
                project_id=project.id,
                content_json=json.dumps(package, ensure_ascii=False),
                model_name=settings.llm_model if client.configured else "development-template",
                prompt_version="analysis-repair-v1",
            )
        )
        run.status, run.step, run.generation_mode, run.completed_at = "completed", "completed", package.get("generation_mode", run.generation_mode), datetime.now(timezone.utc)
        project.status = "completed"
        db.commit()
        return _project_detail(db, project)
    except (AnalysisQualityError, RuntimeError) as exc:
        run.status, run.step, run.error_message, run.completed_at = "failed", "failed", str(exc), datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=502, detail=str(exc)) from exc

@app.get("/api/projects/{project_id}/workspace", response_model=ProjectWorkspaceResponse)
def get_workspace(project_id: str, db: Session = Depends(get_db)) -> ProjectWorkspaceResponse:
    _get_project(db, project_id)
    response = _workspace_response(db, project_id)
    db.commit()
    return response


@app.patch("/api/projects/{project_id}/workspace", response_model=ProjectWorkspaceResponse)
def update_workspace(project_id: str, payload: WorkspaceUpdate, db: Session = Depends(get_db)) -> ProjectWorkspaceResponse:
    _get_project(db, project_id)
    workspace = _ensure_workspace(db, project_id)
    if payload.phase is not None:
        workspace.phase = payload.phase
    if payload.target_duration_seconds is not None:
        workspace.target_duration_seconds = payload.target_duration_seconds
    if payload.output_aspect_ratio is not None:
        workspace.output_aspect_ratio = payload.output_aspect_ratio
    if payload.subtitle_style is not None:
        workspace.subtitle_style_json = json.dumps(payload.subtitle_style.model_dump())
    if payload.review is not None:
        workspace.review_json = json.dumps({**json.loads(workspace.review_json or "{}"), **payload.review})
    db.commit()
    return _workspace_response(db, project_id)


@app.post("/api/projects/{project_id}/scripts", response_model=ScriptVersionResponse, status_code=status.HTTP_201_CREATED)
def create_script(project_id: str, payload: ScriptPayload, db: Session = Depends(get_db)) -> ScriptVersionResponse:
    _get_project(db, project_id)
    script = ScriptVersion(
        project_id=project_id,
        version_number=_next_version(db, ScriptVersion, project_id),
        title=payload.title,
        content_json=json.dumps(payload.model_dump(), ensure_ascii=False),
        status="draft",
    )
    db.add(script)
    _ensure_workspace(db, project_id).phase = "script"
    db.commit()
    db.refresh(script)
    return _script_response(script)


@app.post("/api/projects/{project_id}/timelines", response_model=TimelineVersionResponse, status_code=status.HTTP_201_CREATED)
def create_timeline(project_id: str, payload: TimelinePayload, script_version_id: str | None = None, db: Session = Depends(get_db)) -> TimelineVersionResponse:
    _get_project(db, project_id)
    for clip in payload.clips:
        if clip.end_seconds <= clip.start_seconds:
            raise HTTPException(status_code=400, detail="Timeline clip end must be later than start")
    if script_version_id and not db.get(ScriptVersion, script_version_id):
        raise HTTPException(status_code=404, detail="Script version not found")
    timeline = TimelineVersion(
        project_id=project_id,
        script_version_id=script_version_id,
        version_number=_next_version(db, TimelineVersion, project_id),
        timeline_json=json.dumps(payload.model_dump(), ensure_ascii=False),
        status="draft",
    )
    db.add(timeline)
    _ensure_workspace(db, project_id).phase = "timeline"
    db.commit()
    db.refresh(timeline)
    return _timeline_response(timeline)


@app.post("/api/projects/{project_id}/voiceovers", response_model=VoiceoverResponse, status_code=status.HTTP_201_CREATED)
async def upload_voiceover(project_id: str, audio: UploadFile = File(...), script_version_id: str | None = Form(default=None), db: Session = Depends(get_db)) -> VoiceoverResponse:
    _get_project(db, project_id)
    if script_version_id and not db.get(ScriptVersion, script_version_id):
        raise HTTPException(status_code=404, detail="Script version not found")
    suffix = Path(audio.filename or "voiceover.wav").suffix.lower()
    asset_path = RENDER_DIR / f"voiceover-{uuid.uuid4().hex}{suffix}"
    await _save_upload(audio, asset_path, {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}, max_bytes=2 * 1024 * 1024 * 1024)
    metadata = inspect_video(asset_path)
    asset = VoiceoverAsset(
        project_id=project_id,
        script_version_id=script_version_id,
        path=str(asset_path),
        original_filename=Path(audio.filename or "voiceover").name,
        duration_seconds=metadata.duration_seconds,
    )
    db.add(asset)
    _ensure_workspace(db, project_id).phase = "voiceover"
    db.commit()
    db.refresh(asset)
    return _voiceover_response(asset, project_id)


@app.post("/api/projects/{project_id}/voiceovers/generate", response_model=VoiceoverResponse, status_code=status.HTTP_201_CREATED)
def generate_voiceover(project_id: str, payload: VoiceoverGenerationRequest, db: Session = Depends(get_db)) -> VoiceoverResponse:
    _get_project(db, project_id)
    if not MOSS_API_KEY:
        raise HTTPException(status_code=400, detail="Set MOSS_API_KEY in the server environment before generating voiceover")
    timeline = db.get(TimelineVersion, payload.timeline_version_id) if payload.timeline_version_id else db.scalar(select(TimelineVersion).where(TimelineVersion.project_id == project_id).order_by(TimelineVersion.version_number.desc()))
    if not timeline or timeline.project_id != project_id:
        raise HTTPException(status_code=400, detail="Create a timeline before generating voiceover")
    try:
        audio_path, duration_seconds = synthesize_aligned_voiceover(json.loads(timeline.timeline_json), MOSS_API_KEY, RENDER_DIR, "17b9ed45-a371-49f0-a13d-62aed32f7a9f")
    except MediaGenerationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    asset = VoiceoverAsset(
        project_id=project_id,
        script_version_id=timeline.script_version_id,
        source="t2a_auto",
        path=str(audio_path),
        original_filename=f"auto-voiceover-v{timeline.version_number}.m4a",
        duration_seconds=duration_seconds,
    )
    db.add(asset)
    _ensure_workspace(db, project_id).phase = "voiceover"
    db.commit()
    db.refresh(asset)
    return _voiceover_response(asset, project_id)


@app.post("/api/projects/{project_id}/music/generate", response_model=MusicAssetResponse, status_code=status.HTTP_201_CREATED)
def generate_music(project_id: str, payload: MusicGenerationRequest, db: Session = Depends(get_db)) -> MusicAssetResponse:
    _get_project(db, project_id)
    settings = _settings(db)
    api_key = _decrypt(settings.encrypted_api_key)
    if not api_key:
        raise HTTPException(status_code=400, detail="Configure the MoreAI API Key in model settings before generating music")
    timeline = db.get(TimelineVersion, payload.timeline_version_id) if payload.timeline_version_id else db.scalar(select(TimelineVersion).where(TimelineVersion.project_id == project_id).order_by(TimelineVersion.version_number.desc()))
    if not timeline or timeline.project_id != project_id:
        raise HTTPException(status_code=400, detail="Create a timeline before generating music")
    timeline_data = json.loads(timeline.timeline_json)
    duration_seconds = sum(max(0.0, float(clip.get("end_seconds", 0)) - float(clip.get("start_seconds", 0))) for clip in timeline_data.get("clips", []))
    if duration_seconds <= 0:
        raise HTTPException(status_code=400, detail="Timeline does not contain a renderable duration")
    try:
        audio_path, duration_seconds = generate_matched_music(payload.prompt, duration_seconds, api_key, RENDER_DIR)
    except MediaGenerationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    asset = MusicAsset(
        project_id=project_id,
        timeline_version_id=timeline.id,
        source="music-2.6",
        path=str(audio_path),
        original_filename=f"auto-music-v{timeline.version_number}.m4a",
        prompt=payload.prompt,
        duration_seconds=duration_seconds,
    )
    db.add(asset)
    _ensure_workspace(db, project_id).phase = "voiceover"
    db.commit()
    db.refresh(asset)
    return _music_asset_response(asset, project_id)


@app.get("/api/projects/{project_id}/music/{music_id}/download")
def download_music(project_id: str, music_id: str, db: Session = Depends(get_db)) -> FileResponse:
    _get_project(db, project_id)
    asset = db.get(MusicAsset, music_id)
    if not asset or asset.project_id != project_id or not Path(asset.path).is_file():
        raise HTTPException(status_code=404, detail="Music file not found")
    return FileResponse(asset.path, filename=asset.original_filename)

@app.get("/api/projects/{project_id}/voiceovers/{voiceover_id}/download")
def download_voiceover(project_id: str, voiceover_id: str, db: Session = Depends(get_db)) -> FileResponse:
    _get_project(db, project_id)
    asset = db.get(VoiceoverAsset, voiceover_id)
    if not asset or asset.project_id != project_id or not Path(asset.path).is_file():
        raise HTTPException(status_code=404, detail="Voiceover file not found")
    return FileResponse(asset.path, filename=asset.original_filename)


@app.post("/api/projects/{project_id}/renders", response_model=RenderJobResponse)
def create_render(project_id: str, payload: RenderRequest, db: Session = Depends(get_db)) -> RenderJobResponse:
    project = _get_project(db, project_id)
    if not project.video_path:
        raise HTTPException(status_code=400, detail="Upload a local source video before rendering")
    workspace = _ensure_workspace(db, project_id)
    timeline = db.get(TimelineVersion, payload.timeline_version_id) if payload.timeline_version_id else db.scalar(select(TimelineVersion).where(TimelineVersion.project_id == project_id).order_by(TimelineVersion.version_number.desc()))
    if not timeline or timeline.project_id != project_id:
        raise HTTPException(status_code=400, detail="Create a timeline before rendering")
    voiceover = db.get(VoiceoverAsset, payload.voiceover_asset_id) if payload.voiceover_asset_id else None
    if voiceover and voiceover.project_id != project_id:
        raise HTTPException(status_code=400, detail="Voiceover does not belong to this project")
    music = db.get(MusicAsset, payload.music_asset_id) if payload.music_asset_id else None
    if music and music.project_id != project_id:
        raise HTTPException(status_code=400, detail="Music does not belong to this project")
    render = RenderJob(project_id=project_id, timeline_version_id=timeline.id, voiceover_asset_id=voiceover.id if voiceover else None, kind="final", status="processing")
    db.add(render)
    db.commit()
    try:
        result = render_final_video(
            source_path=Path(project.video_path),
            timeline=json.loads(timeline.timeline_json),
            title=project.title,
            aspect_ratio=workspace.output_aspect_ratio,
            subtitle_style={**DEFAULT_STYLE, **json.loads(workspace.subtitle_style_json or "{}")},
            voiceover_path=Path(voiceover.path) if voiceover else None,
            music_path=Path(music.path) if music else None,
            music_volume=payload.music_volume,
            include_subtitles=payload.include_subtitles,
            mask_source_subtitles=payload.mask_source_subtitles,
            output_name=payload.output_name,
        )
        render.status = "completed"
        render.output_path = str(result.video_path)
        render.output_filename = result.video_path.name
        render.subtitle_path = str(result.subtitle_path) if result.subtitle_path else None
        render.duration_seconds = result.duration_seconds
        render.completed_at = datetime.now(timezone.utc)
        workspace.phase = "review"
        db.commit()
        db.refresh(render)
        return _render_response(render, project_id)
    except RoughCutError as exc:
        render.status, render.error_message, render.completed_at = "failed", str(exc), datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        render.status, render.error_message, render.completed_at = "failed", f"Unexpected render error: {exc}", datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=500, detail="Rendering failed unexpectedly. Check the render job error message and try again.") from exc


@app.get("/api/projects/{project_id}/renders/{render_id}/download")
def download_render(project_id: str, render_id: str, db: Session = Depends(get_db)) -> FileResponse:
    _get_project(db, project_id)
    render = db.get(RenderJob, render_id)
    if not render or render.project_id != project_id or not render.output_path or not Path(render.output_path).is_file():
        raise HTTPException(status_code=404, detail="Rendered video not found")
    return FileResponse(render.output_path, media_type="video/mp4", filename=render.output_filename or "filmagent-final.mp4")


@app.get("/api/projects/{project_id}/renders/{render_id}/subtitles")
def download_render_subtitles(project_id: str, render_id: str, db: Session = Depends(get_db)) -> FileResponse:
    _get_project(db, project_id)
    render = db.get(RenderJob, render_id)
    if not render or render.project_id != project_id or not render.subtitle_path or not Path(render.subtitle_path).is_file():
        raise HTTPException(status_code=404, detail="Rendered subtitle file not found")
    return FileResponse(render.subtitle_path, media_type="application/x-subrip", filename=f"{render.output_filename or 'filmagent'}.srt")


@app.post("/api/projects/{project_id}/rough-cuts", response_model=RoughCutResponse)
def create_rough_cut(project_id: str, db: Session = Depends(get_db)) -> RoughCutResponse:
    project = _get_project(db, project_id)
    if not project.video_path:
        raise HTTPException(status_code=400, detail="Upload a local source video before creating a rough cut")
    package = db.scalar(select(ProductionPackage).where(ProductionPackage.project_id == project.id).order_by(ProductionPackage.created_at.desc()))
    if not package:
        raise HTTPException(status_code=400, detail="Generate a production package before creating a rough cut")
    clips = clip_specs_from_matches(json.loads(package.content_json).get("clip_matches", []), project.duration_seconds)
    cut = RoughCut(project_id=project.id, status="processing", clip_count=len(clips))
    db.add(cut)
    db.commit()
    try:
        output_path, metadata = render_rough_cut(Path(project.video_path), clips, project.title)
        cut.status, cut.output_path, cut.output_filename, cut.duration_seconds, cut.completed_at = "completed", str(output_path), output_path.name, metadata.duration_seconds, datetime.now(timezone.utc)
        db.commit()
        db.refresh(cut)
        return _rough_cut_response(cut, project.id)
    except RoughCutError as exc:
        cut.status, cut.error_message, cut.completed_at = "failed", str(exc), datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/projects/{project_id}/rough-cuts/{rough_cut_id}/download")
def download_rough_cut(project_id: str, rough_cut_id: str, db: Session = Depends(get_db)) -> FileResponse:
    _get_project(db, project_id)
    cut = db.get(RoughCut, rough_cut_id)
    if not cut or cut.project_id != project_id or not cut.output_path or not Path(cut.output_path).is_file():
        raise HTTPException(status_code=404, detail="Rough cut not found")
    return FileResponse(cut.output_path, media_type="video/mp4", filename=cut.output_filename or "filmagent-rough-cut.mp4")


@app.get("/api/projects/{project_id}/export")
def export_package(project_id: str, db: Session = Depends(get_db)) -> JSONResponse:
    _get_project(db, project_id)
    package = db.scalar(select(ProductionPackage).where(ProductionPackage.project_id == project_id).order_by(ProductionPackage.created_at.desc()))
    if not package:
        raise HTTPException(status_code=404, detail="Production package not found")
    return JSONResponse(content=json.loads(package.content_json), headers={"Content-Disposition": f'attachment; filename="filmagent-{project_id}.json"'})


@app.get("/api/projects/{project_id}/export/script")
def export_script(project_id: str, db: Session = Depends(get_db)) -> PlainTextResponse:
    project = _get_project(db, project_id)
    script = db.scalar(select(ScriptVersion).where(ScriptVersion.project_id == project_id).order_by(ScriptVersion.version_number.desc()))
    if not script:
        raise HTTPException(status_code=404, detail="Script not found")
    data = ScriptPayload(**json.loads(script.content_json))
    content = [f"# {data.title}", ""]
    for paragraph in data.paragraphs:
        content.extend([f"## {paragraph.section} ({paragraph.estimated_seconds}s)", paragraph.narration, ""])
    return PlainTextResponse("\n".join(content), headers={"Content-Disposition": f'attachment; filename="{project.title}-script.md"'})


@app.get("/api/admin/settings", response_model=SettingsResponse, dependencies=[Depends(admin_guard)])
def get_settings(db: Session = Depends(get_db)) -> SettingsResponse:
    return _settings_response(_settings(db))


@app.put("/api/admin/settings", response_model=SettingsResponse, dependencies=[Depends(admin_guard)])
def update_settings(payload: SettingsUpdate, db: Session = Depends(get_db)) -> SettingsResponse:
    settings = _settings(db)
    settings.llm_base_url = payload.llm_base_url.rstrip("/")
    settings.llm_model = payload.llm_model.strip()
    settings.temperature = str(payload.temperature)
    if payload.api_key is not None:
        settings.encrypted_api_key = _encrypt(payload.api_key.strip()) if payload.api_key.strip() else None
    db.commit()
    db.refresh(settings)
    return _settings_response(settings)

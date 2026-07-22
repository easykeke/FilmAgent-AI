from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import MOSS_API_KEY
from .main import app, _get_project
from .database import get_db
from .models import VoiceoverAsset
from .models_voiceover_jobs import VoiceoverGenerationJob
from .schemas import VoiceoverGenerationRequest
from .schemas_voiceover_jobs import VoiceoverGenerationJobResponse
from .voiceover_jobs_final import run_voiceover_generation


def _job_response(job: VoiceoverGenerationJob) -> VoiceoverGenerationJobResponse:
    return VoiceoverGenerationJobResponse(
        id=job.id,
        timeline_version_id=job.timeline_version_id,
        status=job.status,
        voiceover_asset_id=job.voiceover_asset_id,
        error_message=job.error_message,
        progress=json.loads(job.progress_json or "{}"),
        created_at=job.created_at,
        completed_at=job.completed_at,
    )



def _completed_job_with_audio(
    db: Session,
    project_id: str,
    timeline_version_id: str,
    voice_id: str | None,
) -> VoiceoverGenerationJob | None:
    job = db.scalar(
        select(VoiceoverGenerationJob)
        .where(
            VoiceoverGenerationJob.project_id == project_id,
            VoiceoverGenerationJob.timeline_version_id == timeline_version_id,
            VoiceoverGenerationJob.voice_id == voice_id,
            VoiceoverGenerationJob.status == "completed",
        )
        .order_by(VoiceoverGenerationJob.created_at.desc())
    )
    if not job or not job.voiceover_asset_id:
        return None
    asset = db.get(VoiceoverAsset, job.voiceover_asset_id)
    return job if asset and Path(asset.path).is_file() else None


def _existing_auto_voiceover_asset(db: Session, project_id: str, script_version_id: str | None) -> VoiceoverAsset | None:
    if not script_version_id:
        return None
    asset = db.scalar(
        select(VoiceoverAsset)
        .where(
            VoiceoverAsset.project_id == project_id,
            VoiceoverAsset.script_version_id == script_version_id,
            VoiceoverAsset.source == "t2a_auto",
        )
        .order_by(VoiceoverAsset.created_at.desc())
    )
    return asset if asset and Path(asset.path).is_file() else None


@app.post("/api/projects/{project_id}/voiceovers/generate", response_model=VoiceoverGenerationJobResponse, status_code=status.HTTP_202_ACCEPTED)
def queue_voiceover_generation(
    project_id: str,
    payload: VoiceoverGenerationRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> VoiceoverGenerationJobResponse:
    _get_project(db, project_id)
    from .models import TimelineVersion

    if not MOSS_API_KEY:
        raise HTTPException(status_code=400, detail="Set MOSS_API_KEY in the server environment before generating voiceover")
    effective_voice_id = "17b9ed45-a371-49f0-a13d-62aed32f7a9f"
    if not effective_voice_id:
        raise HTTPException(status_code=400, detail="Set MOSS_TTS_VOICE_ID before generating voiceover so every segment uses one fixed voice")
    timeline = db.get(TimelineVersion, payload.timeline_version_id) if payload.timeline_version_id else db.scalar(select(TimelineVersion).where(TimelineVersion.project_id == project_id).order_by(TimelineVersion.version_number.desc()))
    if not timeline or timeline.project_id != project_id:
        raise HTTPException(status_code=400, detail="Create a timeline before generating voiceover")
    existing = db.scalar(
        select(VoiceoverGenerationJob)
        .where(
            VoiceoverGenerationJob.project_id == project_id,
            VoiceoverGenerationJob.timeline_version_id == timeline.id,
            VoiceoverGenerationJob.status.in_(("queued", "processing")),
        )
        .order_by(VoiceoverGenerationJob.created_at.desc())
    )
    if existing:
        return _job_response(existing)
    job = VoiceoverGenerationJob(
        id=__import__("uuid").uuid4().hex,
        project_id=project_id,
        timeline_version_id=timeline.id,
        voice_id=effective_voice_id,
        status="processing",
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    background_tasks.add_task(run_voiceover_generation, job.id)
    return _job_response(job)


@app.get("/api/projects/{project_id}/voiceover-jobs", response_model=list[VoiceoverGenerationJobResponse])
def list_voiceover_jobs(project_id: str, db: Session = Depends(get_db)) -> list[VoiceoverGenerationJobResponse]:
    _get_project(db, project_id)
    jobs = db.scalars(select(VoiceoverGenerationJob).where(VoiceoverGenerationJob.project_id == project_id).order_by(VoiceoverGenerationJob.created_at.desc())).all()
    return [_job_response(job) for job in jobs]

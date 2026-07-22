from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from .database import SessionLocal
from .main import _decrypt, _ensure_workspace, _settings
from .media_generation import MediaGenerationError, synthesize_aligned_voiceover
from .models import TimelineVersion, VoiceoverAsset
from .models_voiceover_jobs import VoiceoverGenerationJob


def run_voiceover_generation(job_id: str) -> None:
    db: Session = SessionLocal()
    try:
        job = db.get(VoiceoverGenerationJob, job_id)
        if not job or job.status != "processing":
            return
        timeline = db.get(TimelineVersion, job.timeline_version_id)
        if not timeline or timeline.project_id != job.project_id:
            raise RuntimeError("The selected timeline is no longer available")
        api_key = _decrypt(_settings(db).encrypted_api_key)
        if not api_key:
            raise RuntimeError("MoreAI API Key is not configured")
        audio_path, duration_seconds = synthesize_aligned_voiceover(
            json.loads(timeline.timeline_json), api_key, Path("../data/renders"), job.voice_id or None
        )
        asset = VoiceoverAsset(
            project_id=job.project_id,
            script_version_id=timeline.script_version_id,
            source="t2a_auto",
            path=str(audio_path.resolve()),
            original_filename=f"auto-voiceover-v{timeline.version_number}-natural.m4a",
            duration_seconds=duration_seconds,
        )
        db.add(asset)
        job.status = "completed"
        job.voiceover_asset_id = asset.id
        job.completed_at = datetime.now(timezone.utc)
        _ensure_workspace(db, job.project_id).phase = "voiceover"
        db.commit()
    except Exception as exc:
        db.rollback()
        job = db.get(VoiceoverGenerationJob, job_id)
        if job:
            job.status = "failed"
            job.error_message = str(exc)
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        db.close()

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .database import SessionLocal
from .config import MOSS_API_KEY, RENDER_DIR
from .media_generation import synthesize_aligned_voiceover
from .models import TimelineVersion, VoiceoverAsset
from .models_voiceover_jobs import VoiceoverGenerationJob


def recover_interrupted_voiceover_jobs() -> int:
    """Release jobs left running when the backend process was stopped."""
    db = SessionLocal()
    try:
        jobs = db.query(VoiceoverGenerationJob).filter(VoiceoverGenerationJob.status.in_(("queued", "processing"))).all()
        if not jobs:
            return 0
        completed_at = datetime.now(timezone.utc)
        for job in jobs:
            job.status = "failed"
            job.error_message = "Automatic voiceover generation was interrupted when the server stopped. Generate it again to resume; completed voice segments are preserved in the local cache."
            job.completed_at = completed_at
        db.commit()
        return len(jobs)
    finally:
        db.close()


def run_voiceover_generation(job_id: str) -> None:
    db = SessionLocal()
    try:
        job = db.get(VoiceoverGenerationJob, job_id)
        if not job or job.status != "processing":
            return
        timeline = db.get(TimelineVersion, job.timeline_version_id)
        if not timeline or timeline.project_id != job.project_id:
            raise RuntimeError("The selected timeline is no longer available")
        # Delayed imports keep the job runner independent of application import order.
        from .main import _ensure_workspace

        if not MOSS_API_KEY:
            raise RuntimeError("MOSS_API_KEY is not configured")

        def persist_progress(progress: dict[str, int | str]) -> None:
            current = db.get(VoiceoverGenerationJob, job_id)
            if not current:
                return
            current.progress_json = json.dumps(progress, ensure_ascii=False)
            db.commit()

        persist_progress({"current_segment": 0, "total_segments": 0, "completed_segments": 0, "cache_hits": 0, "state": "preparing"})
        audio_path, duration_seconds = synthesize_aligned_voiceover(
            json.loads(timeline.timeline_json),
            MOSS_API_KEY,
            RENDER_DIR,
            "17b9ed45-a371-49f0-a13d-62aed32f7a9f",
            progress_callback=persist_progress,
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
        db.flush()
        job.status = "completed"
        job.voiceover_asset_id = asset.id
        job.completed_at = datetime.now(timezone.utc)
        _ensure_workspace(db, job.project_id).phase = "voiceover"
        db.commit()
    except Exception as exc:
        db.rollback()
        job = db.get(VoiceoverGenerationJob, job_id)
        if job:
            progress = json.loads(job.progress_json or "{}")
            current = int(progress.get("current_segment") or 0)
            total = int(progress.get("total_segments") or 0)
            position = f" at segment {current}/{total}" if total else ""
            job.status = "failed"
            job.error_message = f"Automatic voiceover failed{position}: {exc}"
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        db.close()
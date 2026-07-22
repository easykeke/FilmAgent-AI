from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import select

from .database import SessionLocal
from .models import ProductionPackage, Project, ScriptVersion, Subtitle, TimelineVersion, WorkflowRun
from .schemas import ScriptPayload, SubtitleSegment


INTERRUPTED_WORKFLOW_MESSAGE = (
    "Asset generation was interrupted when the server stopped. Generate the assets again to resume."
)

POLICY_BLOCK_MARKERS = ("new_sensitive", "safety_guardrail_blocked", "content safety")


def _is_provider_policy_block(error: Exception) -> bool:
    message = str(error).lower()
    return any(marker in message for marker in POLICY_BLOCK_MARKERS)


class _TemplateOnlyClient:
    configured = False


def recover_interrupted_workflow_runs() -> int:
    """Make unfinished runs retryable after a server restart."""
    db = SessionLocal()
    try:
        runs = db.scalars(select(WorkflowRun).where(WorkflowRun.status.in_(("queued", "running")))).all()
        if not runs:
            return 0
        completed_at = datetime.now(timezone.utc)
        project_ids = {run.project_id for run in runs}
        for run in runs:
            run.status = "failed"
            run.step = "failed"
            run.error_message = INTERRUPTED_WORKFLOW_MESSAGE
            run.completed_at = completed_at
        for project_id in project_ids:
            project = db.get(Project, project_id)
            if project and project.status == "processing":
                project.status = "failed"
        db.commit()
        return len(runs)
    finally:
        db.close()


def run_workflow_generation(run_id: str) -> None:
    """Run a durable production-package generation request outside the HTTP response."""
    db = SessionLocal()
    try:
        run = db.get(WorkflowRun, run_id)
        if not run or run.status != "running":
            return
        project = db.get(Project, run.project_id)
        subtitle = db.scalar(select(Subtitle).where(Subtitle.project_id == run.project_id))
        if not project or not subtitle:
            raise RuntimeError("The project or its subtitles are no longer available")

        # Import here to avoid a circular dependency while the API module registers routes.
        from .main import ALLOW_DEVELOPMENT_TEMPLATE, _decrypt, _ensure_workspace, _next_version, _settings, _timeline_from_package
        from .llm import LLMConfiguration, OpenAICompatibleClient
        from .workflow import run_workflow

        settings = _settings(db)
        client = OpenAICompatibleClient(
            LLMConfiguration(
                settings.llm_base_url,
                settings.llm_model,
                _decrypt(settings.encrypted_api_key),
                float(settings.temperature),
            )
        )
        run.generation_mode = "llm" if client.configured else "development_template"
        run.step = "story_analysis"
        db.commit()

        segments = [SubtitleSegment(**item) for item in json.loads(subtitle.segments_json)]
        workspace = _ensure_workspace(db, project.id)
        try:
            package = run_workflow(project.title, segments, client, ALLOW_DEVELOPMENT_TEMPLATE, workspace.target_duration_seconds)
        except RuntimeError as exc:
            if not _is_provider_policy_block(exc):
                raise
            package = run_workflow(
                project.title,
                segments,
                _TemplateOnlyClient(),
                True,
                workspace.target_duration_seconds,
            )
            package.setdefault("review", {}).setdefault("risks", []).append(
                "\u4e0a\u6e38\u6a21\u578b\u56e0\u5185\u5bb9\u5b89\u5168\u7b56\u7565\u62d2\u7edd\u4e86\u539f\u5b57\u5e55\uff1b\u5df2\u751f\u6210\u9700\u4eba\u5de5\u6838\u9a8c\u7684\u672c\u5730\u6a21\u677f\u8d44\u4ea7\u3002"
            )
        script_data = ScriptPayload(**package["narration_script"])
        script = ScriptVersion(
            project_id=project.id,
            version_number=_next_version(db, ScriptVersion, project.id),
            title=script_data.title,
            content_json=json.dumps(script_data.model_dump(), ensure_ascii=False),
            status="generated",
        )
        db.add(script)
        db.flush()
        timeline_data = _timeline_from_package(package, script_data)
        db.add(
            TimelineVersion(
                project_id=project.id,
                script_version_id=script.id,
                version_number=_next_version(db, TimelineVersion, project.id),
                timeline_json=json.dumps(timeline_data.model_dump(), ensure_ascii=False),
                status="generated",
            )
        )
        db.add(
            ProductionPackage(
                project_id=project.id,
                content_json=json.dumps(package, ensure_ascii=False),
                model_name=settings.llm_model if client.configured else "development-template",
            )
        )
        run.status = "completed"
        run.step = "completed"
        run.generation_mode = package["generation_mode"]
        run.completed_at = datetime.now(timezone.utc)
        project.status = "completed"
        _ensure_workspace(db, project.id).phase = "script"
        db.commit()
    except Exception as exc:
        db.rollback()
        run = db.get(WorkflowRun, run_id)
        if run:
            run.status = "failed"
            run.step = "failed"
            run.error_message = str(exc)
            run.completed_at = datetime.now(timezone.utc)
            project = db.get(Project, run.project_id)
            if project:
                project.status = "failed"
            db.commit()
    finally:
        db.close()
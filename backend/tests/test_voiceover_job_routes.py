from app.app_server import app


def test_async_voiceover_route_replaces_the_synchronous_route():
    routes = [route for route in app.router.routes if getattr(route, "path", None) == "/api/projects/{project_id}/voiceovers/generate"]
    assert len(routes) == 1
    assert getattr(routes[0], "status_code", None) == 202


def test_voiceover_job_progress_accepts_numeric_counts_and_text_state():
    from app.schemas_voiceover_jobs import VoiceoverGenerationJobResponse

    payload = VoiceoverGenerationJobResponse(
        id="job",
        timeline_version_id="timeline",
        status="processing",
        voiceover_asset_id=None,
        error_message=None,
        progress={"current_segment": 2, "total_segments": 9, "state": "requesting"},
        created_at=None,
        completed_at=None,
    )
    assert payload.progress["state"] == "requesting"

def test_recovery_marks_interrupted_voiceover_jobs_as_retryable(monkeypatch):
    from app import voiceover_jobs_final

    job = type("Job", (), {"status": "processing", "error_message": None, "completed_at": None})()

    class Query:
        def filter(self, *_args):
            return self

        def all(self):
            return [job]

    class Session:
        def __init__(self):
            self.committed = False
            self.closed = False

        def query(self, _model):
            return Query()

        def commit(self):
            self.committed = True

        def close(self):
            self.closed = True

    session = Session()
    monkeypatch.setattr(voiceover_jobs_final, "SessionLocal", lambda: session)

    assert voiceover_jobs_final.recover_interrupted_voiceover_jobs() == 1
    assert job.status == "failed"
    assert "Generate it again to resume" in job.error_message
    assert job.completed_at is not None
    assert session.committed and session.closed

def test_completed_job_is_reused_only_when_its_audio_file_exists(tmp_path):
    from app import main_voiceover_jobs

    job = type("Job", (), {"voiceover_asset_id": "asset"})()
    asset = type("Asset", (), {"path": str(tmp_path / "voice.m4a")})()

    class Session:
        def scalar(self, _statement):
            return job

        def get(self, _model, item_id):
            return asset if item_id == "asset" else None

    db = Session()
    assert main_voiceover_jobs._completed_job_with_audio(db, "project", "timeline", None) is None

    (tmp_path / "voice.m4a").write_bytes(b"audio")
    assert main_voiceover_jobs._completed_job_with_audio(db, "project", "timeline", None) is job

def test_existing_auto_voiceover_asset_requires_matching_script_and_file(tmp_path):
    from app import main_voiceover_jobs

    asset = type("Asset", (), {"path": str(tmp_path / "voice.m4a")})()

    class Session:
        def scalar(self, _statement):
            return asset

    db = Session()
    assert main_voiceover_jobs._existing_auto_voiceover_asset(db, "project", None) is None
    assert main_voiceover_jobs._existing_auto_voiceover_asset(db, "project", "script") is None

    (tmp_path / "voice.m4a").write_bytes(b"audio")
    assert main_voiceover_jobs._existing_auto_voiceover_asset(db, "project", "script") is asset

def test_completed_auto_voiceover_can_be_regenerated_with_the_locked_voice():
    from app import main_voiceover_jobs

    source = open(main_voiceover_jobs.__file__, encoding="utf-8").read()
    assert "completed_job = _completed_job_with_audio" not in source
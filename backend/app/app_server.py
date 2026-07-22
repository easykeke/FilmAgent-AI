from __future__ import annotations

# Register the persistent job model before the main application's startup hook
# calls Base.metadata.create_all().
from . import models_voiceover_jobs  # noqa: F401
from .main import app


for route in tuple(app.router.routes):
    if getattr(route, "path", None) == "/api/projects/{project_id}/voiceovers/generate" and "POST" in (getattr(route, "methods", set()) or set()):
        app.router.routes.remove(route)


from . import main_voiceover_jobs  # noqa: E402, F401
from .voiceover_jobs_final import recover_interrupted_voiceover_jobs  # noqa: E402
from .workflow_jobs import recover_interrupted_workflow_runs  # noqa: E402


@app.on_event("startup")
def recover_voiceover_jobs_after_restart() -> None:
    recover_interrupted_voiceover_jobs()
    recover_interrupted_workflow_runs()
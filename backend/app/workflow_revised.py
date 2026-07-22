from __future__ import annotations

from . import workflow_legacy as _legacy
from .timing import assess_narration_timing, estimate_narration_seconds


SYSTEM_CONTEXT = _legacy.SYSTEM_CONTEXT
WorkflowState = _legacy.WorkflowState
build_workflow = _legacy.build_workflow
_normalise_source_times = _legacy._normalise_source_times
_normalise_script_result = _legacy._normalise_script_result


def _apply_natural_pacing(package: dict, target_duration_seconds: int) -> dict:
    script = package["narration_script"]
    paragraphs = script.get("paragraphs") or []
    for paragraph in paragraphs:
        paragraph["estimated_seconds"] = estimate_narration_seconds(str(paragraph.get("narration") or ""))
    actual_duration = sum(item["estimated_seconds"] for item in paragraphs)
    assessment = assess_narration_timing((str(item.get("narration") or "") for item in paragraphs), target_duration_seconds)
    script["estimated_duration_minutes"] = round(actual_duration / 60, 2)
    package["commentary_plan"] = {
        **package.get("commentary_plan", {}),
        "target_duration_minutes": target_duration_seconds / 60,
        "recommended_duration_minutes": round(assessment.recommended_duration_seconds / 60, 2),
        "timing_assessment": assessment.as_dict(),
        "sections": [{"name": item["section"], "duration_seconds": item["estimated_seconds"], "goal": "推进故事"} for item in paragraphs],
    }
    by_section = {item["section"]: item for item in paragraphs}
    matches = []
    for index, match in enumerate(package.get("clip_matches") or []):
        section = str(match.get("narration_section") or "")
        paragraph = by_section.get(section)
        if not paragraph:
            continue
        start = (paragraph.get("source_times") or [match.get("start_seconds", index * 8)])[0]
        matches.append({**match, "narration_section": section, "start_seconds": start, "end_seconds": start + paragraph["estimated_seconds"]})
    if len(matches) == len(paragraphs):
        package["clip_matches"] = matches
    return package


def _shortform_package(title, segments, client, target_duration_seconds):
    return _apply_natural_pacing(_legacy._shortform_package(title, segments, client, target_duration_seconds), target_duration_seconds)


def _longform_package(title, segments, client, target_duration_seconds):
    return _apply_natural_pacing(_legacy._longform_package(title, segments, client, target_duration_seconds), target_duration_seconds)


def run_workflow(title, segments, client, allow_template, target_duration_seconds=75):
    if client.configured and target_duration_seconds <= 180:
        return _shortform_package(title, segments, client, target_duration_seconds)
    if client.configured:
        return _longform_package(title, segments, client, target_duration_seconds)
    package = _legacy.run_workflow(title, segments, client, allow_template, target_duration_seconds)
    return _apply_natural_pacing(package, target_duration_seconds)

from __future__ import annotations

import re
from typing import Any

from .subtitles import as_context


ANALYSIS_SCHEMA = {
    "summary": "string",
    "characters": [{"name": "string", "role": "string", "relationship": "string"}],
    "story_structure": [{"phase": "string", "range": "string", "purpose": "string", "evidence": "string"}],
    "story_points": [{"time": 0, "type": "string", "description": "string", "importance": "high|medium|low"}],
}
LATIN_RE = re.compile(r"[A-Za-z]")


class AnalysisQualityError(RuntimeError):
    """Raised when an analysis response is not usable by an editor."""


def _text(value: Any) -> str:
    return str(value or "").strip()


def _contains_latin(value: Any) -> bool:
    return bool(LATIN_RE.search(_text(value)))


def _items_contain_latin(items: list[dict[str, Any]]) -> bool:
    # time and importance are internal machine fields; all other values are shown to editors.
    return any(
        _contains_latin(value)
        for item in items
        for key, value in item.items()
        if key not in {"time", "importance"}
    )


def normalise_analysis(value: Any) -> dict[str, Any]:
    raw = value.get("analysis") if isinstance(value, dict) and isinstance(value.get("analysis"), dict) else value
    raw = raw if isinstance(raw, dict) else {}

    characters = []
    for item in raw.get("characters") or []:
        if isinstance(item, dict):
            clean = {key: _text(item.get(key)) for key in ("name", "role", "relationship")}
            if all(clean.values()):
                characters.append(clean)

    phases = []
    for item in raw.get("story_structure") or raw.get("three_act_structure") or []:
        if isinstance(item, dict):
            clean = {
                "phase": _text(item.get("phase") or item.get("act")),
                "range": _text(item.get("range")),
                "purpose": _text(item.get("purpose")),
                "evidence": _text(item.get("evidence")),
            }
            if all(clean.values()):
                phases.append(clean)

    points = []
    for item in raw.get("story_points") or []:
        if not isinstance(item, dict):
            continue
        try:
            time = max(0.0, float(item.get("time")))
        except (TypeError, ValueError):
            continue
        clean = {
            "time": time,
            "type": _text(item.get("type")),
            "description": _text(item.get("description")),
            "importance": _text(item.get("importance")).lower(),
        }
        if clean["type"] and clean["description"] and clean["importance"] in {"high", "medium", "low"}:
            points.append(clean)

    return {
        "summary": _text(raw.get("summary")),
        "characters": characters,
        "story_structure": phases,
        "story_points": points,
    }


def analysis_gaps(value: Any) -> list[str]:
    analysis = normalise_analysis(value)
    raw = value.get("analysis") if isinstance(value, dict) and isinstance(value.get("analysis"), dict) else value
    raw = raw if isinstance(raw, dict) else {}
    gaps = []
    if not analysis["summary"] or _contains_latin(analysis["summary"]):
        gaps.append("summary")
    if not analysis["characters"] or _items_contain_latin(analysis["characters"]):
        gaps.append("characters")
    # Old three_act_structure values remain display-compatible, but fresh analysis
    # must contain dynamic Chinese narrative phases in story_structure.
    if (
        not raw.get("story_structure")
        or not 3 <= len(analysis["story_structure"]) <= 8
        or _items_contain_latin(analysis["story_structure"])
    ):
        gaps.append("story_structure")
    if not 6 <= len(analysis["story_points"]) <= 12 or _items_contain_latin(analysis["story_points"]):
        gaps.append("story_points")
    return gaps


def _merge(existing: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    return {
        "summary": update["summary"] or existing["summary"],
        "characters": update["characters"] or existing["characters"],
        "story_structure": update["story_structure"] or existing["story_structure"],
        "story_points": update["story_points"] or existing["story_points"],
    }


def _fallback_story_points(segments: list[Any]) -> list[dict[str, Any]]:
    """Create Chinese, time-traceable review points when model output is incomplete."""
    if not segments:
        return []
    count = min(12, max(6, min(len(segments), 8)))
    return [
        {
            "time": float(segments[round(index * (len(segments) - 1) / (count - 1))].start_seconds),
            "type": "\u5b57\u5e55\u65f6\u95f4\u8282\u70b9",
            "description": "\u539f\u5b57\u5e55\u4f4d\u4e8e\u8be5\u65f6\u95f4\u70b9\uff0c\u5efa\u8bae\u4eba\u5de5\u6838\u9a8c\u5177\u4f53\u60c5\u8282\u3002",
            "importance": "medium",
        }
        for index in range(count)
    ]

def _development_template(segments: list[Any]) -> dict[str, Any]:
    if not segments:
        raise AnalysisQualityError("\u751f\u6210\u5267\u60c5\u5206\u6790\u9700\u8981\u5b57\u5e55")
    sample_indexes = sorted({round(index * (len(segments) - 1) / 5) for index in range(6)})
    if len(sample_indexes) < 6:
        sample_indexes = list(range(min(6, len(segments))))
    first, middle, last = segments[0], segments[len(segments) // 2], segments[-1]
    return {
        "summary": "\u5f00\u53d1\u6a21\u677f\u5206\u6790\uff1a\u8bf7\u914d\u7f6e\u6a21\u578b\u540e\u751f\u6210\u57fa\u4e8e\u5b57\u5e55\u4e8b\u5b9e\u7684\u6b63\u5f0f\u5206\u6790\u3002",
        "characters": [{"name": "\u5f85\u6838\u5b9e\u4eba\u7269", "role": "\u8bf7\u6839\u636e\u5b57\u5e55\u786e\u8ba4\u8eab\u4efd", "relationship": "\u5f85\u4eba\u5de5\u6838\u9a8c\u5173\u7cfb"}],
        "story_structure": [
            {"phase": "\u5f00\u7aef\u8bbe\u5b9a", "range": f"0:00-{middle.start_seconds:.0f}", "purpose": "\u4ea4\u4ee3\u80cc\u666f\u4e0e\u51b2\u7a81", "evidence": first.text},
            {"phase": "\u4e2d\u6bb5\u63a8\u8fdb", "range": f"{middle.start_seconds:.0f}-{last.start_seconds:.0f}", "purpose": "\u63a8\u9ad8\u51b2\u7a81\u4e0e\u6d89\u53ca\u540e\u679c", "evidence": middle.text},
            {"phase": "\u7ed3\u5c40\u6536\u675f", "range": f"{last.start_seconds:.0f}-\u7ed3\u675f", "purpose": "\u5b8c\u6210\u7ed3\u5c40\u6216\u7559\u4e0b\u60ac\u5ff5", "evidence": last.text},
        ],
        "story_points": [
            {"time": segments[index].start_seconds, "type": "\u5267\u60c5\u8282\u70b9", "description": segments[index].text, "importance": "medium"}
            for index in sample_indexes
        ],
    }


def generate_story_analysis(title: str, segments: list[Any], client: Any, allow_template: bool, existing: dict[str, Any] | None = None) -> dict[str, Any]:
    """Generate or repair analysis only; callers retain script, timeline, and media assets."""
    completed = normalise_analysis(existing or {})
    if not analysis_gaps(completed):
        return completed
    if not client.configured:
        if not allow_template:
            raise AnalysisQualityError("\u751f\u6210\u5b8c\u6574\u5267\u60c5\u5206\u6790\u9700\u5148\u914d\u7f6e\u6a21\u578b")
        completed = _merge(completed, normalise_analysis(_development_template(segments)))
        if analysis_gaps(completed):
            raise AnalysisQualityError("\u5f00\u53d1\u6a21\u677f\u65e0\u6cd5\u751f\u6210\u5b8c\u6574\u5267\u60c5\u5206\u6790")
        return completed

    context = as_context(segments, max_chars=60_000)
    field_instructions = {
        "summary": "只返回包含 summary 的 JSON 对象。用两到四句简体中文概括故事核心、主要冲突与当前可确认的结局信息；不得出现英文或拉丁字母。",
        "characters": "\u53ea\u8fd4\u56de\u5305\u542b characters \u7684 JSON \u5bf9\u8c61\u3002\u751f\u6210\u4e00\u4e2a\u6216\u591a\u4e2a\u4eba\u7269\uff0c\u6bcf\u9879\u5305\u542b name\u3001role\u3001relationship\u3002\u4eba\u540d\u3001\u8eab\u4efd\u4e0e\u5173\u7cfb\u53ea\u80fd\u57fa\u4e8e\u5b57\u5e55\u4e8b\u5b9e\u3002",
        "story_structure": "\u53ea\u8fd4\u56de\u5305\u542b story_structure \u7684 JSON \u5bf9\u8c61\u3002\u6309\u771f\u5b9e\u5267\u60c5\u8f6c\u6298\u5212\u5206 3 \u81f3 8 \u4e2a\u53d9\u4e8b\u5206\u5e55\uff0c\u4e0d\u8981\u5957\u56fa\u5b9a\u4e09\u5e55\u6a21\u677f\u3002\u6bcf\u9879\u5305\u542b phase\u3001range\u3001purpose\u3001evidence\uff0crange \u5fc5\u987b\u4f7f\u7528\u5b57\u5e55\u65f6\u95f4\u8303\u56f4\uff0cevidence \u5fc5\u987b\u662f\u5b57\u5e55\u652f\u6301\u7684\u4e8b\u5b9e\u3002",
        "story_points": "\u53ea\u8fd4\u56de\u5305\u542b story_points \u7684 JSON \u5bf9\u8c61\u3002\u751f\u6210 6 \u81f3 12 \u4e2a\u6309\u65f6\u95f4\u6392\u5e8f\u7684\u5173\u952e\u5267\u60c5\u8282\u70b9\u3002\u6bcf\u9879\u5305\u542b\u6765\u81ea\u5b57\u5e55\u65f6\u95f4\u8f74\u7684\u6570\u5b57 time\u3001type\u3001description\u4ee5\u53ca high\u3001medium \u6216 low \u4e2d\u7684 importance\u3002",
    }
    retries_remaining = {field: 2 for field in field_instructions}
    while missing := analysis_gaps(completed):
        field = missing[0]
        if retries_remaining[field] <= 0:
            if field == "story_points":
                completed = {**completed, "story_points": _fallback_story_points(segments)}
                continue
            raise AnalysisQualityError(f"剧情分析补全后仍不完整：{', '.join(analysis_gaps(completed))}")
        retries_remaining[field] -= 1
        prompt = (
            f"\u4f60\u6b63\u5728\u4e3a\u300a{title}\u300b\u751f\u6210\u5267\u60c5\u5206\u6790\u3002{field_instructions[field]}"
            "\n\n\u5f3a\u5236\u8981\u6c42\uff1a\u6240\u6709\u5c55\u793a\u7ed9\u7528\u6237\u7684\u503c\u5fc5\u987b\u4f7f\u7528\u7b80\u4f53\u4e2d\u6587\uff0c\u4e0d\u5f97\u51fa\u73b0\u4efb\u4f55\u82f1\u6587\u5355\u8bcd\u6216\u62c9\u4e01\u5b57\u6bcd\u3002\u82f1\u6587\u4eba\u540d\u3001\u5730\u540d\u3001\u673a\u6784\u540d\u3001\u9636\u6bb5\u540d\u79f0\u5747\u8bf7\u8bd1\u4e3a\u4e2d\u6587\u3002"
            "\n\u53ea\u80fd\u4f7f\u7528\u5b57\u5e55\u652f\u6301\u7684\u4e8b\u5b9e\uff0c\u4e0d\u5f97\u865a\u6784\u4eba\u7269\u3001\u52a8\u673a\u3001\u4e8b\u4ef6\u6216\u53f0\u8bcd\u3002\u4ec5\u8f93\u51fa JSON\uff0c\u4e0d\u8981\u4f5c\u89e3\u91ca\u6216 Markdown\u3002\n\n"
            f"\u5b57\u5e55\u65f6\u95f4\u8f74\uff1a\n{context}"
        )
        response = client.complete_json(
            "\u4f60\u662f\u5f71\u89c6\u89e3\u8bf4\u7684\u5267\u60c5\u5206\u6790\u52a9\u624b\u3002\u4ec5\u8f93\u51fa JSON\uff0c\u5e76\u786e\u4fdd\u6240\u6709\u53ef\u89c1\u6587\u672c\u90fd\u662f\u7b80\u4f53\u4e2d\u6587\u3002",
            prompt,
            ANALYSIS_SCHEMA,
        )
        completed = _merge(completed, normalise_analysis(response))

    return completed
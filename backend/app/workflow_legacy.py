from __future__ import annotations

import re

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from .llm import OpenAICompatibleClient
from .schemas import SubtitleSegment
from .subtitles import as_context


class WorkflowState(TypedDict, total=False):
    title: str
    subtitle_segments: list[SubtitleSegment]
    subtitle_context: str
    generation_mode: str
    analysis: dict[str, Any]
    plan: dict[str, Any]
    script: dict[str, Any]
    clip_matches: list[dict[str, Any]]
    review: dict[str, Any]
    package: dict[str, Any]
    target_duration_seconds: int


SYSTEM_CONTEXT = """你是 FilmAgent AI 的影视解说导演助手。仅基于提供的字幕事实工作，不能编造未出现的剧情、人物或镜头。输出必须是简体中文 JSON，不包含 Markdown 代码块。影视解说是二次创作辅助，必须保留人工复核点。"""


def _json_prompt(task: str, context: str, extra: str = "") -> str:
    return f"任务：{task}\n{extra}\n\n字幕时间轴：\n{context}"


def _template_analysis(state: WorkflowState) -> dict[str, Any]:
    segments = state["subtitle_segments"]
    beginning = "；".join(item.text for item in segments[:3])
    ending = "；".join(item.text for item in segments[-3:])
    midpoint = segments[len(segments) // 2]
    return {
        "summary": "开发模板：请配置模型后生成基于完整字幕的正式剧情分析。",
        "characters": [{"name": "待 AI 识别", "role": "请结合字幕确认人物身份", "relationship": "待分析"}],
        "three_act_structure": [
            {"act": "第一幕", "range": "00:00 - 约 1/4", "purpose": "人物、目标与冲突建立", "evidence": beginning},
            {"act": "第二幕", "range": "约 1/4 - 约 3/4", "purpose": "阻力升级与关键反转", "evidence": midpoint.text},
            {"act": "第三幕", "range": "约 3/4 - 结束", "purpose": "冲突收束与结局", "evidence": ending},
        ],
        "story_points": [
            {"time": segments[0].start_seconds, "type": "开场", "description": segments[0].text, "importance": "high"},
            {"time": midpoint.start_seconds, "type": "中段", "description": midpoint.text, "importance": "high"},
            {"time": segments[-1].start_seconds, "type": "结局", "description": segments[-1].text, "importance": "high"},
        ],
    }


def _normalise_source_times(value: Any) -> list[float]:
    values = value if isinstance(value, list) else [value]
    times: list[float] = []
    for item in values:
        if isinstance(item, (int, float)):
            times.append(float(item))
            continue
        match = re.search(r"\d+(?:\.\d+)?", str(item))
        if match:
            times.append(float(match.group()))
    return times


def _normalise_script_result(result: dict[str, Any], title: str, target_seconds: int) -> dict[str, Any]:
    nested_script = result.get("script") or result.get("narration_script") or {}
    if not isinstance(nested_script, dict):
        nested_script = {}
    paragraphs = result.get("paragraphs") or nested_script.get("paragraphs") or result.get("_list") or ([] if not (result.get("narration") or result.get("text")) else [result])
    if isinstance(paragraphs, dict):
        paragraphs = [paragraphs]
    cleaned = []
    for index, item in enumerate(paragraphs):
        if not isinstance(item, dict):
            continue
        narration = str(item.get("narration") or item.get("text") or "").strip()
        if not narration:
            continue
        cleaned.append({
            "section": str(item.get("section") or f"段落 {index + 1}")[:120],
            "estimated_seconds": max(3 if target_seconds <= 180 else 8, min(12 if target_seconds <= 180 else 24, int(item.get("estimated_seconds") or item.get("duration_seconds") or (5 if target_seconds <= 180 else 15)))),
            "narration": narration,
            "source_times": _normalise_source_times(item.get("source_times") or item.get("source_time") or []),
        })
    if not cleaned:
        raise RuntimeError("模型没有返回可用的解说段落")
    return {"title": str(result.get("title") or nested_script.get("title") or title)[:255], "estimated_duration_minutes": max(0.1, target_seconds / 60), "paragraphs": cleaned}


def build_workflow(client: OpenAICompatibleClient, allow_template: bool, target_duration_seconds: int):
    def analyze(state: WorkflowState) -> dict[str, Any]:
        if not client.configured:
            if not allow_template:
                raise RuntimeError("模型未配置，且开发模板模式已关闭")
            return {"generation_mode": "development_template", "analysis": _template_analysis(state)}
        schema = {
            "summary": "string",
            "characters": [{"name": "string", "role": "string", "relationship": "string"}],
            "three_act_structure": [{"act": "string", "range": "string", "purpose": "string", "evidence": "string"}],
            "story_points": [{"time": 0, "type": "string", "description": "string", "importance": "high|medium|low"}],
        }
        result = client.complete_json(
            SYSTEM_CONTEXT,
            _json_prompt("分析剧情、人物关系、三幕结构和 6-12 个关键剧情节点。严格输出以下结构。", state["subtitle_context"], f"JSON 结构示例：{schema}"),
            schema,
        )
        return {"generation_mode": "llm", "analysis": result}

    def direct(state: WorkflowState) -> dict[str, Any]:
        if state["generation_mode"] == "development_template":
            return {
                "plan": {
                    "target_duration_minutes": 12,
                    "hook": "开发模板钩子：先确认字幕和剧情事实，再用一个关键反差切入。",
                    "sections": [
                        {"name": "开场钩子", "duration_seconds": 45, "goal": "抛出主冲突"},
                        {"name": "人物与设定", "duration_seconds": 120, "goal": "交代关键人物和规则"},
                        {"name": "冲突升级", "duration_seconds": 360, "goal": "按因果压缩关键转折"},
                        {"name": "高潮与结局", "duration_seconds": 150, "goal": "完成反转并收束"},
                        {"name": "收尾", "duration_seconds": 45, "goal": "留下主题或讨论点"},
                    ],
                }
            }
        result = client.complete_json(
            SYSTEM_CONTEXT,
            _json_prompt(
                f"以约 {target_duration_seconds} 秒为目标设计适合抖音短视频的影视解说导演方案。前 3 秒必须有冲突或反差钩子；后续每 3-6 秒要有新的信息或情绪推进。输出 hook 和 sections，每节包含 name、duration_seconds、goal、story_point_refs。",
                state["subtitle_context"],
                f"剧情分析：{state['analysis']}",
            ),
            {},
        )
        return {"plan": result}

    def write_script(state: WorkflowState) -> dict[str, Any]:
        if state["generation_mode"] == "development_template":
            points = state["analysis"]["story_points"]
            paragraphs = [
                {"section": "开场", "estimated_seconds": 35, "narration": "开发模板：这里应以影片最强冲突或反差建立钩子，正式使用前请由模型根据字幕生成。", "source_times": [points[0]["time"]]},
                {"section": "故事推进", "estimated_seconds": 90, "narration": f"从字幕可见，故事进入关键节点：{points[1]['description']}。此处应补足因果和人物动机。", "source_times": [points[1]["time"]]},
                {"section": "结局收束", "estimated_seconds": 45, "narration": f"故事最终落在：{points[-1]['description']}。人工复核结局信息和剧透尺度后再定稿。", "source_times": [points[-1]["time"]]},
            ]
            return {"script": {"title": state["title"], "estimated_duration_minutes": 12, "paragraphs": paragraphs}}
        result = client.complete_json(
            SYSTEM_CONTEXT,
            _json_prompt(
                f"依据导演方案写一篇约 {target_duration_seconds} 秒的短视频影视解说稿。输出 title、estimated_duration_minutes、paragraphs。每段必须是 3-7 秒可说完的一句或两句短文案，开场第一句要直接制造悬念或反差；避免空泛总结、避免复述原片台词、避免长句。每段包含 section、estimated_seconds、narration、source_times。语言有节奏但不得虚构。",
                state["subtitle_context"],
                f"导演方案：{state['plan']}\n剧情分析：{state['analysis']}",
            ),
            {},
        )
        return {"script": _normalise_script_result(result, state["title"], target_duration_seconds)}

    def match_scenes(state: WorkflowState) -> dict[str, Any]:
        if state["generation_mode"] == "development_template":
            return {
                "clip_matches": [
                    {
                        "narration_section": item["section"],
                        "start_seconds": item["source_times"][0],
                        "end_seconds": item["source_times"][0] + 8,
                        "purpose": "开发模板：请在剪辑前查看真实画面并精确修订区间。",
                        "confidence": "low",
                    }
                    for item in state["script"]["paragraphs"]
                ]
            }
        result = client.complete_json(
            SYSTEM_CONTEXT,
            _json_prompt(
                "逐段将短旁白匹配到字幕时间轴，输出 clip_matches。每项必须对应一个 narration_section，片段优先 3-7 秒且与旁白信息点匹配；开场可优先强冲突画面。每项包含 narration_section、start_seconds、end_seconds、purpose、confidence。只推荐可由字幕支撑的区间。",
                state["subtitle_context"],
                f"解说稿：{state['script']}",
            ),
            {},
        )
        return {"clip_matches": result.get("clip_matches") or result.get("_list") or []}

    def review(state: WorkflowState) -> dict[str, Any]:
        if state["generation_mode"] == "development_template":
            return {"review": {"status": "needs_human_review", "checks": ["开发模板不可直接发布", "核验人物、因果和结局", "逐镜头复核版权与画面匹配"], "score": None}}
        result = client.complete_json(
            SYSTEM_CONTEXT,
            f"审核以下影视解说生产包，输出 status、score、checks、risks。重点检查字幕事实依据、叙事完整性、镜头匹配与人工复核事项。\n{state}",
            {},
        )
        return {"review": result}

    def package(state: WorkflowState) -> dict[str, Any]:
        return {
            "package": {
                "generation_mode": state["generation_mode"],
                "summary": state["analysis"].get("summary", ""),
                "characters": state["analysis"].get("characters", []),
                "three_act_structure": state["analysis"].get("three_act_structure", []),
                "story_points": state["analysis"].get("story_points", []),
                "commentary_plan": state["plan"],
                "narration_script": state["script"],
                "clip_matches": state["clip_matches"],
                "review": state["review"],
            }
        }

    graph = StateGraph(WorkflowState)
    graph.add_node("analyze", analyze)
    graph.add_node("direct", direct)
    graph.add_node("write_script", write_script)
    graph.add_node("match_scenes", match_scenes)
    graph.add_node("review", review)
    graph.add_node("package", package)
    graph.add_edge(START, "analyze")
    graph.add_edge("analyze", "direct")
    graph.add_edge("direct", "write_script")
    graph.add_edge("write_script", "match_scenes")
    graph.add_edge("match_scenes", "review")
    graph.add_edge("review", "package")
    graph.add_edge("package", END)
    return graph.compile()


def _shortform_package(title: str, segments: list[SubtitleSegment], client: OpenAICompatibleClient, target_duration_seconds: int) -> dict[str, Any]:
    result = client.complete_json(
        SYSTEM_CONTEXT,
        _json_prompt(
            f"为 {target_duration_seconds} 秒竖屏短视频一次性生成生产包。只输出 JSON 对象，字段为 summary、hook、paragraphs、clip_matches。paragraphs 必须是 10-18 条短句旁白，每条 3-7 秒，第一条在 3 秒内抛出冲突或反差；每项有 section、estimated_seconds、narration、source_times。clip_matches 必须与每个 section 对应，每项有 narration_section、start_seconds、end_seconds、purpose、confidence，镜头优先 3-7 秒。只使用字幕支持的事实，不得复述原片台词或编造剧情。",
            as_context(segments, max_chars=8_000),
        ),
        {},
    )
    script = _normalise_script_result({"title": result.get("title", title), "paragraphs": result.get("paragraphs") or result.get("_list") or []}, title, target_duration_seconds)
    sections = {item["section"]: item for item in script["paragraphs"]}
    raw_matches = result.get("clip_matches") or result.get("matches") or []
    matches = []
    for index, item in enumerate(raw_matches):
        if not isinstance(item, dict):
            continue
        section = str(item.get("narration_section") or item.get("section") or "")
        if section not in sections:
            continue
        paragraph = sections[section]
        # Short-form models often return a 0-targetDuration editorial timeline here.
        # Prefer the paragraph's source timestamps whenever they are available.
        source_times = paragraph["source_times"]
        times = _normalise_source_times([item.get("start_seconds"), item.get("end_seconds")])
        start = source_times[0] if source_times else (times[0] if times else float(index * 5))
        end = start + min(7, max(3, paragraph["estimated_seconds"]))
        matches.append({"narration_section": section, "start_seconds": start, "end_seconds": end, "purpose": str(item.get("purpose") or "推进叙事"), "confidence": str(item.get("confidence") or "medium")})
    if not matches:
        for index, paragraph in enumerate(script["paragraphs"]):
            start = (paragraph["source_times"] or [float(index * 5)])[0]
            matches.append({"narration_section": paragraph["section"], "start_seconds": start, "end_seconds": start + min(7, max(3, paragraph["estimated_seconds"])), "purpose": "短视频叙事推进", "confidence": "medium"})
    return {
        "generation_mode": "llm",
        "summary": str(result.get("summary") or "基于字幕生成的短视频解说方案。"),
        "characters": result.get("characters") or [],
        "three_act_structure": result.get("three_act_structure") or [],
        "story_points": result.get("story_points") or [],
        "commentary_plan": {"target_duration_minutes": target_duration_seconds / 60, "hook": str(result.get("hook") or "开场冲突"), "sections": [{"name": item["section"], "duration_seconds": item["estimated_seconds"], "goal": "推进故事"} for item in script["paragraphs"]]},
        "narration_script": script,
        "clip_matches": matches,
        "review": {"status": "needs_human_review", "checks": ["核验剧情事实", "试听旁白节奏", "复核镜头匹配"], "risks": []},
    }


def _longform_package(title: str, segments: list[SubtitleSegment], client: OpenAICompatibleClient, target_duration_seconds: int) -> dict[str, Any]:
    chapter_count = 6
    chapter_size = max(1, (len(segments) + chapter_count - 1) // chapter_count)
    chapter_target = max(90, round(target_duration_seconds / chapter_count))
    paragraphs: list[dict[str, Any]] = []
    chapter_summaries: list[str] = []

    for chapter_index in range(chapter_count):
        chapter_segments = segments[chapter_index * chapter_size:(chapter_index + 1) * chapter_size]
        if not chapter_segments:
            continue
        result = client.complete_json(
            SYSTEM_CONTEXT,
            _json_prompt(
                f"这是完整影视解说的第 {chapter_index + 1}/{chapter_count} 章。为本章生成约 {chapter_target} 秒的 16:9 横版解说内容。只输出 JSON 对象，字段为 summary、paragraphs。paragraphs 必须有 5-6 段，每段 14-24 秒，按本章剧情因果顺序写自然简体中文旁白；每项必须有 section、estimated_seconds、narration、source_times。禁止复述原片台词、禁止编造字幕之外事实。source_times 必须选自本章字幕时间。",
                as_context(chapter_segments, max_chars=2_500),
            ),
            {},
        )
        try:
            chapter_script = _normalise_script_result(result, title, chapter_target)
        except RuntimeError as exc:
            raise RuntimeError(f"第 {chapter_index + 1} 章未返回可用段落：{exc}") from exc
        for item in chapter_script["paragraphs"]:
            item["section"] = f"第{chapter_index + 1}章·{item['section']}"
            paragraphs.append(item)
        summary = str(result.get("summary") or "").strip()
        if summary:
            chapter_summaries.append(summary)

    if len(paragraphs) < 6:
        raise RuntimeError("模型未返回足够的长解说段落")
    total = sum(item["estimated_seconds"] for item in paragraphs)
    scale = target_duration_seconds / total
    for item in paragraphs:
        item["estimated_seconds"] = max(8, min(24, round(item["estimated_seconds"] * scale)))
    # Correct any rounding drift on the final section.
    drift = target_duration_seconds - sum(item["estimated_seconds"] for item in paragraphs)
    paragraphs[-1]["estimated_seconds"] = max(8, min(30, paragraphs[-1]["estimated_seconds"] + drift))

    matches = []
    for index, paragraph in enumerate(paragraphs):
        start = (paragraph["source_times"] or [float(index * 15)])[0]
        matches.append({
            "narration_section": paragraph["section"],
            "start_seconds": start,
            "end_seconds": start + paragraph["estimated_seconds"],
            "purpose": "长解说叙事推进",
            "confidence": "medium",
        })
    return {
        "generation_mode": "llm",
        "summary": "\n".join(chapter_summaries) or "基于字幕生成的完整影视解说方案。",
        "characters": [],
        "three_act_structure": [],
        "story_points": [],
        "commentary_plan": {
            "target_duration_minutes": target_duration_seconds / 60,
            "hook": paragraphs[0]["narration"],
            "sections": [{"name": item["section"], "duration_seconds": item["estimated_seconds"], "goal": "推进故事"} for item in paragraphs],
        },
        "narration_script": {"title": title, "estimated_duration_minutes": target_duration_seconds / 60, "paragraphs": paragraphs},
        "clip_matches": matches,
        "review": {"status": "needs_human_review", "checks": ["核验剧情事实", "试听旁白节奏", "复核镜头匹配"], "risks": []},
    }

def run_workflow(title: str, segments: list[SubtitleSegment], client: OpenAICompatibleClient, allow_template: bool, target_duration_seconds: int = 75) -> dict[str, Any]:
    if client.configured and target_duration_seconds <= 180:
        return _shortform_package(title, segments, client, target_duration_seconds)
    if client.configured:
        return _longform_package(title, segments, client, target_duration_seconds)
    workflow = build_workflow(client, allow_template, target_duration_seconds)
    result = workflow.invoke({"title": title, "subtitle_segments": segments, "subtitle_context": as_context(segments), "target_duration_seconds": target_duration_seconds})
    return result["package"]

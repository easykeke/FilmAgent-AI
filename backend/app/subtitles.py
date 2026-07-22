from __future__ import annotations

import re

from .schemas import SubtitleSegment


TIME_RANGE_RE = re.compile(
    r"(?P<start>\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})\s*-->\s*(?P<end>\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})"
)


def _to_seconds(value: str) -> float:
    hours, minutes, seconds = value.replace(",", ".").split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def parse_srt(raw_srt: str) -> list[SubtitleSegment]:
    normalized = raw_srt.replace("\r\n", "\n").strip()
    segments: list[SubtitleSegment] = []
    for block in re.split(r"\n\s*\n", normalized):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        time_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if time_index is None:
            continue
        match = TIME_RANGE_RE.search(lines[time_index])
        if not match:
            raise ValueError(f"无法解析字幕时间轴：{lines[time_index]}")
        text = " ".join(lines[time_index + 1 :]).strip()
        if not text:
            continue
        start_seconds = _to_seconds(match.group("start"))
        end_seconds = _to_seconds(match.group("end"))
        if end_seconds <= start_seconds:
            raise ValueError("字幕结束时间必须晚于开始时间")
        segments.append(
            SubtitleSegment(
                index=len(segments) + 1,
                start_seconds=start_seconds,
                end_seconds=end_seconds,
                text=text,
            )
        )
    if not segments:
        raise ValueError("未在输入中找到有效 SRT 字幕段")
    return segments


def as_context(segments: list[SubtitleSegment], max_chars: int = 24000) -> str:
    lines: list[str] = []
    count = 0
    for segment in segments:
        line = f"[{segment.start_seconds:.1f}-{segment.end_seconds:.1f}] {segment.text}"
        if count + len(line) > max_chars:
            break
        lines.append(line)
        count += len(line)
    return "\n".join(lines)

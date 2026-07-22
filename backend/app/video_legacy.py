from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from .config import FFMPEG_BIN, FFPROBE_BIN, RENDER_DIR


@dataclass
class VideoMetadata:
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None


@dataclass(frozen=True)
class ClipSpec:
    start_seconds: float
    end_seconds: float
    label: str


class RoughCutError(RuntimeError):
    pass


def command_available(command: str) -> bool:
    return bool(Path(command).is_file() or shutil.which(command))


def inspect_video(path: Path) -> VideoMetadata:
    if command_available(FFPROBE_BIN):
        result = subprocess.run(
            [FFPROBE_BIN, "-v", "error", "-show_entries", "format=duration", "-show_streams", "-of", "json", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
        if result.returncode == 0:
            try:
                payload = json.loads(result.stdout)
                stream = next((item for item in payload.get("streams", []) if item.get("codec_type") == "video"), {})
                duration = payload.get("format", {}).get("duration")
                return VideoMetadata(
                    duration_seconds=float(duration) if duration else None,
                    width=stream.get("width"),
                    height=stream.get("height"),
                )
            except (ValueError, TypeError, json.JSONDecodeError):
                pass
    if not command_available(FFMPEG_BIN):
        return VideoMetadata()
    try:
        result = subprocess.run([FFMPEG_BIN, "-hide_banner", "-i", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return VideoMetadata()
    duration_match = re.search(r"Duration:\s*(\d{2}):(\d{2}):(\d{2}[.,]\d+)", result.stderr)
    size_match = re.search(r"\b(\d{2,5})x(\d{2,5})(?:\s|,)", result.stderr)
    duration_seconds = None
    if duration_match:
        duration_seconds = (
            int(duration_match.group(1)) * 3600
            + int(duration_match.group(2)) * 60
            + float(duration_match.group(3).replace(",", "."))
        )
    return VideoMetadata(
        duration_seconds=duration_seconds,
        width=int(size_match.group(1)) if size_match else None,
        height=int(size_match.group(2)) if size_match else None,
    )

def clip_specs_from_matches(matches: list[dict], duration_seconds: float | None) -> list[ClipSpec]:
    max_duration = duration_seconds or float("inf")
    clips: list[ClipSpec] = []
    for index, match in enumerate(matches, start=1):
        try:
            start = max(0.0, float(match["start_seconds"]))
            end = min(max_duration, float(match["end_seconds"]))
        except (KeyError, TypeError, ValueError):
            continue
        if end - start < 0.25:
            continue
        clips.append(ClipSpec(start_seconds=start, end_seconds=end, label=str(match.get("narration_section", f"Clip {index}"))))
    if not clips:
        raise RoughCutError("生产包中没有可用于剪辑的有效镜头区间")
    return clips


def _run_ffmpeg(arguments: list[str]) -> None:
    try:
        result = subprocess.run(arguments, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800, check=False)
    except FileNotFoundError as exc:
        raise RoughCutError("未找到 FFmpeg。请安装 FFmpeg 或设置 FFMPEG_BIN 为 ffmpeg.exe 的绝对路径") from exc
    except subprocess.TimeoutExpired as exc:
        raise RoughCutError("自动粗剪超时，请减少镜头数量或缩短片段时长") from exc
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "FFmpeg 未返回错误信息").strip()
        raise RoughCutError(f"FFmpeg 剪辑失败：{message[-1000:]}")


def render_rough_cut(source_path: Path, clips: list[ClipSpec], title: str) -> tuple[Path, VideoMetadata]:
    if not source_path.is_file():
        raise RoughCutError("原始视频文件不存在，无法生成自动粗剪")
    if not command_available(FFMPEG_BIN):
        raise RoughCutError("未找到 FFmpeg。请安装 FFmpeg 或设置 FFMPEG_BIN 为 ffmpeg.exe 的绝对路径")
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    render_id = uuid.uuid4().hex
    safe_stem = "".join(char if char.isalnum() or char in "-_" else "_" for char in title)[:48] or "filmagent"
    output_path = RENDER_DIR / f"{safe_stem}-rough-cut-{render_id[:8]}.mp4"
    with tempfile.TemporaryDirectory(prefix="filmagent-", dir=RENDER_DIR) as temp_dir:
        temp = Path(temp_dir)
        segment_paths: list[Path] = []
        for index, clip in enumerate(clips, start=1):
            segment_path = temp / f"segment-{index:03d}.mp4"
            _run_ffmpeg([
                FFMPEG_BIN, "-y", "-ss", f"{clip.start_seconds:.3f}", "-i", str(source_path),
                "-t", f"{clip.end_seconds - clip.start_seconds:.3f}",
                "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-movflags", "+faststart", str(segment_path),
            ])
            segment_paths.append(segment_path)
        concat_path = temp / "concat.txt"
        concat_lines = []
        for segment_path in segment_paths:
            safe_path = segment_path.resolve().as_posix().replace("'", "'\\''")
            concat_lines.append(f"file '{safe_path}'")
        concat_path.write_text("\n".join(concat_lines), encoding="utf-8")
        _run_ffmpeg([
            FFMPEG_BIN, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_path),
            "-c", "copy", "-movflags", "+faststart", str(output_path),
        ])
    metadata = inspect_video(output_path)
    if metadata.duration_seconds is None:
        metadata.duration_seconds = sum(clip.end_seconds - clip.start_seconds for clip in clips)
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RoughCutError("FFmpeg 未生成有效的粗剪视频")
    return output_path, metadata

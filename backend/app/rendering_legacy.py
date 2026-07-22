from __future__ import annotations

import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from .config import FFMPEG_BIN, RENDER_DIR
from .delivery import DeliveryBeat, narration_beats, visual_cuts
from .delivery import DeliveryBeat, narration_beats, visual_cuts
from .video import ClipSpec, RoughCutError, command_available, inspect_video


@dataclass(frozen=True)
class RenderResult:
    video_path: Path
    subtitle_path: Path | None
    duration_seconds: float | None


def _run(arguments: list[str], timeout: int = 3600) -> None:
    try:
        result = subprocess.run(arguments, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError as exc:
        raise RoughCutError("未找到 FFmpeg，请配置 FFMPEG_BIN") from exc
    except subprocess.TimeoutExpired as exc:
        raise RoughCutError("成片渲染超时，请缩短时间线或降低输出分辨率") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "FFmpeg 未返回错误信息").strip()
        raise RoughCutError(f"成片渲染失败：{detail[-1400:]}")


def _escape_subtitle_path(path: Path) -> str:
    value = path.resolve().as_posix().replace("'", r"\'")
    if len(value) >= 2 and value[1] == ":":
        value = value[0] + r"\:" + value[2:]
    return value


def _resolution(aspect_ratio: str) -> tuple[int, int]:
    if aspect_ratio == "16:9":
        return (1280, 720)
    if aspect_ratio == "1:1":
        return (1080, 1080)
    return (720, 1280)


def _srt_timestamp(seconds: float) -> str:
    milliseconds = max(0, int(round(seconds * 1000)))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, milliseconds = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d},{milliseconds:03d}"


def write_narration_srt(beats: list[DeliveryBeat], output_path: Path) -> None:
    entries: list[str] = []
    cursor = 0.0
    for index, beat in enumerate(beats, start=1):
        entries.extend([str(index), f"{_srt_timestamp(cursor)} --> {_srt_timestamp(cursor + beat.duration)}", beat.narration_text, ""])
        cursor += beat.duration
    output_path.write_text("\n".join(entries), encoding="utf-8")


def _clip_specs(beats: list[DeliveryBeat], source_duration: float | None) -> list[ClipSpec]:
    max_duration = source_duration if source_duration is not None else float("inf")
    specs: list[ClipSpec] = []
    for index, beat in enumerate(visual_cuts(beats), start=1):
        start = max(0.0, beat.source_start)
        end = min(max_duration, beat.source_end)
        if end - start >= 0.25:
            specs.append(ClipSpec(start, end, beat.section or f"镜头 {index}"))
    if not specs:
        raise RoughCutError("时间线中没有可渲染的有效镜头")
    return specs


def render_final_video(
    source_path: Path,
    timeline: dict,
    title: str,
    aspect_ratio: str,
    subtitle_style: dict,
    voiceover_path: Path | None,
    music_path: Path | None,
    music_volume: float,
    include_subtitles: bool,
    output_name: str | None = None,
) -> RenderResult:
    if not source_path.is_file():
        raise RoughCutError("原始视频文件不存在，无法渲染成片")
    if not command_available(FFMPEG_BIN):
        raise RoughCutError("未找到 FFmpeg，请配置 FFMPEG_BIN")

    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    source_metadata = inspect_video(source_path)
    beats = narration_beats(timeline)
    if not beats:
        raise RoughCutError("时间线中没有可用于旁白交付的文本")
    clips = _clip_specs(beats, source_metadata.duration_seconds)
    width, height = _resolution(aspect_ratio)
    render_id = uuid.uuid4().hex[:8]
    stem = "".join(char if char.isalnum() or char in "-_" else "_" for char in (output_name or title))[:52] or "filmagent"
    output_path = RENDER_DIR / f"{stem}-final-{render_id}.mp4"
    subtitle_path = RENDER_DIR / f"{stem}-final-{render_id}.srt" if include_subtitles else None

    with tempfile.TemporaryDirectory(prefix="filmagent-final-", dir=RENDER_DIR) as temp_dir:
        temp = Path(temp_dir)
        segment_paths: list[Path] = []
        video_filter = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},eq=contrast=1.04:saturation=1.05,setsar=1"
        for index, clip in enumerate(clips, start=1):
            segment_path = temp / f"segment-{index:03d}.mp4"
            _run([
                FFMPEG_BIN, "-y", "-ss", f"{clip.start_seconds:.3f}", "-i", str(source_path),
                "-t", f"{clip.end_seconds - clip.start_seconds:.3f}", "-map", "0:v:0", "-map", "0:a?",
                "-vf", video_filter, "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-ar", "48000", "-movflags", "+faststart", str(segment_path),
            ])
            segment_paths.append(segment_path)

        concat_path = temp / "concat.txt"
        concat_path.write_text("\n".join(f"file '{path.resolve().as_posix()}'" for path in segment_paths), encoding="utf-8")
        assembled_path = temp / "assembled.mp4"
        _run([FFMPEG_BIN, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_path), "-c", "copy", str(assembled_path)])

        current_path = assembled_path
        if voiceover_path and voiceover_path.is_file() and music_path and music_path.is_file():
            mixed_path = temp / "mixed.mp4"
            _run([
                FFMPEG_BIN, "-y", "-i", str(assembled_path), "-i", str(voiceover_path), "-stream_loop", "-1", "-i", str(music_path),
                "-filter_complex", f"[0:a]volume=0.10,aresample=48000[amb];[1:a]aresample=48000[voice];[2:a]volume={music_volume:.3f},aresample=48000[music];[amb][music][voice]amix=inputs=3:duration=first:dropout_transition=0[a]",
                "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-shortest", str(mixed_path),
            ])
            current_path = mixed_path
        elif voiceover_path and voiceover_path.is_file():
            voiced_path = temp / "voiced.mp4"
            _run([
                FFMPEG_BIN, "-y", "-i", str(assembled_path), "-i", str(voiceover_path),
                "-filter_complex", "[0:a]volume=0.12,aresample=48000[amb];[1:a]aresample=48000[voice];[amb][voice]amix=inputs=2:duration=first:dropout_transition=0[a]",
                "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-shortest", str(voiced_path),
            ])
            current_path = voiced_path
        elif music_path and music_path.is_file():
            music_only_path = temp / "music-only.mp4"
            _run([
                FFMPEG_BIN, "-y", "-i", str(assembled_path), "-stream_loop", "-1", "-i", str(music_path),
                "-filter_complex", f"[0:a]volume=0.14,aresample=48000[amb];[1:a]volume={music_volume:.3f},aresample=48000[music];[amb][music]amix=inputs=2:duration=first:dropout_transition=0[a]",
                "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-shortest", str(music_only_path),
            ])
            current_path = music_only_path

        if subtitle_path:
            write_narration_srt(beats, subtitle_path)
            if subtitle_style.get("enabled", True) and subtitle_path.stat().st_size:
                style = (
                    f"FontSize={subtitle_style.get('font_size', 24)},"
                    f"PrimaryColour=&H{subtitle_style.get('font_color', 'FFFFFF')},"
                    f"OutlineColour=&H{subtitle_style.get('outline_color', '111111')},"
                    f"Outline={subtitle_style.get('outline_width', 2)},"
                    f"MarginV={subtitle_style.get('bottom_margin', 48)},Alignment=2"
                )
                _run([
                    FFMPEG_BIN, "-y", "-i", str(current_path),
                    "-vf", f"subtitles='{_escape_subtitle_path(subtitle_path)}':force_style='{style}'",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-c:a", "copy", "-movflags", "+faststart", str(output_path),
                ])
            else:
                _run([FFMPEG_BIN, "-y", "-i", str(current_path), "-c", "copy", "-movflags", "+faststart", str(output_path)])
        else:
            _run([FFMPEG_BIN, "-y", "-i", str(current_path), "-c", "copy", "-movflags", "+faststart", str(output_path)])

    metadata = inspect_video(output_path)
    if metadata.duration_seconds is None:
        metadata.duration_seconds = sum(clip.end_seconds - clip.start_seconds for clip in clips)
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RoughCutError("未生成有效成片")
    return RenderResult(video_path=output_path, subtitle_path=subtitle_path, duration_seconds=metadata.duration_seconds)
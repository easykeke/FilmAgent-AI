from __future__ import annotations

import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from .config import FFMPEG_BIN, RENDER_DIR
from .delivery import DeliveryBeat, narration_beats, visual_cuts
from .video import ClipSpec, RoughCutError, command_available, inspect_video


@dataclass(frozen=True)
class RenderResult:
    video_path: Path
    subtitle_path: Path | None
    duration_seconds: float | None


def _run(arguments: list[str], timeout: int = 3600) -> None:
    try:
        result = subprocess.run(arguments, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
    except FileNotFoundError as exc:
        raise RoughCutError("FFmpeg is not available") from exc
    except subprocess.TimeoutExpired as exc:
        raise RoughCutError("Final render timed out") from exc
    if result.returncode != 0:
        raise RoughCutError(f"Final render failed: {(result.stderr or result.stdout or '')[-1400:]}")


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


def _source_subtitle_mask_filter(width: int, height: int) -> str:
    """Blur the lower source region where burned-in subtitles normally live."""
    mask_height = max(96, round(height * 0.22))
    y = height - mask_height
    return (
        f"split=2[base][copy];"
        f"[copy]crop={width}:{mask_height}:0:{y},boxblur=luma_radius=18:luma_power=2[blurred];"
        f"[base][blurred]overlay=0:{y}"
    )


def _srt_timestamp(seconds: float) -> str:
    milliseconds = max(0, int(round(seconds * 1000)))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, milliseconds = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d},{milliseconds:03d}"


def write_narration_srt(beats: list[DeliveryBeat], output_path: Path) -> None:
    entries: list[str] = []
    cursor = 0.0
    index = 1
    for beat in beats:
        text = beat.subtitle_text
        if text:
            entries.extend([str(index), f"{_srt_timestamp(cursor)} --> {_srt_timestamp(cursor + beat.subtitle_duration)}", text, ""])
            index += 1
        cursor += beat.duration
    output_path.write_text("\n".join(entries), encoding="utf-8")


def _clip_specs(beats: list[DeliveryBeat], source_duration: float | None) -> list[ClipSpec]:
    max_duration = source_duration if source_duration is not None else float("inf")
    specs: list[ClipSpec] = []
    for index, beat in enumerate(visual_cuts(beats), start=1):
        start = max(0.0, beat.source_start)
        end = min(max_duration, beat.source_end)
        if end - start >= 0.25:
            specs.append(ClipSpec(start, end, beat.section or f"clip {index}", beat.duration, beat.audio_mode))
    if not specs:
        raise RoughCutError("Timeline has no renderable clips")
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
    mask_source_subtitles: bool = True,
    output_name: str | None = None,
    delivery_timing: list[dict] | None = None,
) -> RenderResult:
    if not source_path.is_file():
        raise RoughCutError("Source video does not exist")
    if not command_available(FFMPEG_BIN):
        raise RoughCutError("FFmpeg is not available")

    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    source_metadata = inspect_video(source_path)
    try:
        beats = narration_beats(timeline, delivery_timing)
    except ValueError as exc:
        raise RoughCutError(str(exc)) from exc
    if not beats:
        raise RoughCutError("Timeline has no usable audio or narration beats")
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
            source_duration = clip.end_seconds - clip.start_seconds
            source_take = min(source_duration, clip.delivery_duration)
            pad_duration = max(0.0, clip.delivery_duration - source_take)
            original_volume = 1.0 if clip.audio_mode == "original_anchor" else 0.10 if clip.audio_mode == "narration" else 0.0
            command = [
                FFMPEG_BIN, "-y", "-ss", f"{clip.start_seconds:.3f}", "-i", str(source_path),
                "-t", f"{source_take:.3f}",
            ]
            if mask_source_subtitles:
                complex_filter = (
                    f"[0:v]{video_filter},{_source_subtitle_mask_filter(width, height)},"
                    f"tpad=stop_mode=clone:stop_duration={pad_duration:.3f}[v]"
                )
                command.extend(["-filter_complex", complex_filter, "-map", "[v]"])
            else:
                command.extend(["-map", "0:v:0", "-vf", f"{video_filter},tpad=stop_mode=clone:stop_duration={pad_duration:.3f}"])
            command.extend([
                "-map", "0:a?", "-af", f"volume={original_volume:.3f},apad=pad_dur={pad_duration:.3f}", "-t", f"{clip.delivery_duration:.3f}",
                "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-ar", "48000", "-movflags", "+faststart", str(segment_path),
            ])
            _run(command)
            segment_paths.append(segment_path)

        concat_path = temp / "concat.txt"
        concat_path.write_text("\n".join(f"file '{path.resolve().as_posix()}'" for path in segment_paths), encoding="utf-8")
        assembled_path = temp / "assembled.mp4"
        _run([FFMPEG_BIN, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_path), "-c", "copy", str(assembled_path)])

        current_path = assembled_path
        # The voice track contains narration beats only. Original-audio anchors are
        # intentionally left uncovered in the assembled source audio.
        if voiceover_path and voiceover_path.is_file() and music_path and music_path.is_file():
            mixed_path = temp / "mixed.mp4"
            _run([
                FFMPEG_BIN, "-y", "-i", str(assembled_path), "-i", str(voiceover_path), "-stream_loop", "-1", "-i", str(music_path),
                "-filter_complex", f"[0:a]aresample=48000[amb];[1:a]aresample=48000[voice];[2:a]volume={music_volume:.3f},aresample=48000[music];[amb][music][voice]amix=inputs=3:duration=first:dropout_transition=0[a]",
                "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-shortest", str(mixed_path),
            ])
            current_path = mixed_path
        elif voiceover_path and voiceover_path.is_file():
            voiced_path = temp / "voiced.mp4"
            _run([
                FFMPEG_BIN, "-y", "-i", str(assembled_path), "-i", str(voiceover_path),
                "-filter_complex", "[0:a]aresample=48000[amb];[1:a]aresample=48000[voice];[amb][voice]amix=inputs=2:duration=first:dropout_transition=0[a]",
                "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-shortest", str(voiced_path),
            ])
            current_path = voiced_path
        elif music_path and music_path.is_file():
            music_only_path = temp / "music-only.mp4"
            _run([
                FFMPEG_BIN, "-y", "-i", str(assembled_path), "-stream_loop", "-1", "-i", str(music_path),
                "-filter_complex", f"[0:a]aresample=48000[amb];[1:a]volume={music_volume:.3f},aresample=48000[music];[amb][music]amix=inputs=2:duration=first:dropout_transition=0[a]",
                "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-shortest", str(music_only_path),
            ])
            current_path = music_only_path

        if subtitle_path:
            write_narration_srt(beats, subtitle_path)
            if subtitle_style.get("enabled", True) and subtitle_path.stat().st_size:
                style = f"FontSize={subtitle_style.get('font_size', 24)},PrimaryColour=&H{subtitle_style.get('font_color', 'FFFFFF')},OutlineColour=&H{subtitle_style.get('outline_color', '111111')},Outline={subtitle_style.get('outline_width', 2)},MarginV={subtitle_style.get('bottom_margin', 48)},Alignment=2"
                _run([FFMPEG_BIN, "-y", "-i", str(current_path), "-vf", f"subtitles='{_escape_subtitle_path(subtitle_path)}':force_style='{style}'", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-c:a", "copy", "-movflags", "+faststart", str(output_path)])
            else:
                _run([FFMPEG_BIN, "-y", "-i", str(current_path), "-c", "copy", "-movflags", "+faststart", str(output_path)])
        else:
            _run([FFMPEG_BIN, "-y", "-i", str(current_path), "-c", "copy", "-movflags", "+faststart", str(output_path)])

    metadata = inspect_video(output_path)
    if metadata.duration_seconds is None:
        metadata.duration_seconds = sum(clip.delivery_duration for clip in clips)
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RoughCutError("Final render file is invalid")
    return RenderResult(video_path=output_path, subtitle_path=subtitle_path, duration_seconds=metadata.duration_seconds)

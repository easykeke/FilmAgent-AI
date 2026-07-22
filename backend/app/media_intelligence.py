from __future__ import annotations

import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

import httpx

from .config import ASR_API_KEY, ASR_BASE_URL, ASR_CHUNK_SECONDS, ASR_MODEL, ASR_RETRY_ATTEMPTS, FFMPEG_BIN
from .schemas import SubtitleSegment
from .video import RoughCutError, command_available


class TranscriptionError(RuntimeError):
    pass


def _seconds(value: str) -> float:
    hours, minutes, seconds = value.replace(',', '.').split(':')
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _segments_from_verbose_json(payload: dict) -> list[SubtitleSegment]:
    segments = []
    for item in payload.get('segments') or []:
        text = str(item.get('text', '')).strip()
        if not text:
            continue
        segments.append(SubtitleSegment(index=len(segments) + 1, start_seconds=float(item.get('start', 0)), end_seconds=float(item.get('end', 0)), text=text))
    return segments


def _response_text(payload: dict) -> str:
    return str(payload.get('text') or '').strip()


def _segments_from_srt(raw_srt: str) -> list[SubtitleSegment]:
    blocks = re.split(r'\n\s*\n', raw_srt.replace('\r\n', '\n').strip())
    segments = []
    pattern = re.compile(r'(\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})')
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        time_index = next((index for index, line in enumerate(lines) if '-->' in line), None)
        if time_index is None:
            continue
        match = pattern.search(lines[time_index])
        if not match:
            continue
        text = ' '.join(lines[time_index + 1:]).strip()
        if text:
            segments.append(SubtitleSegment(index=len(segments) + 1, start_seconds=_seconds(match.group(1)), end_seconds=_seconds(match.group(2)), text=text))
    if not segments:
        raise TranscriptionError('ASR returned SRT without valid segments')
    return segments


def segments_to_srt(segments: list[SubtitleSegment]) -> str:
    def stamp(value: float) -> str:
        milliseconds = max(0, round(value * 1000))
        hours, remainder = divmod(milliseconds, 3_600_000)
        minutes, remainder = divmod(remainder, 60_000)
        seconds, milliseconds = divmod(remainder, 1000)
        return f'{hours:02d}:{minutes:02d}:{seconds:02d},{milliseconds:03d}'
    return '\n\n'.join(f'{index}\n{stamp(segment.start_seconds)} --> {stamp(segment.end_seconds)}\n{segment.text}' for index, segment in enumerate(segments, start=1))


def _media_content_type(media_path: Path) -> str:
    return {
        '.mp3': 'audio/mpeg',
        '.wav': 'audio/wav',
        '.m4a': 'audio/mp4',
        '.aac': 'audio/aac',
        '.ogg': 'audio/ogg',
        '.flac': 'audio/flac',
    }.get(media_path.suffix.lower(), 'application/octet-stream')


def _asr_request(media_path: Path, language: str | None) -> tuple[list[SubtitleSegment], str]:
    endpoint = f'{ASR_BASE_URL.rstrip("/")}/audio/transcriptions'
    last_error = ''
    for attempt in range(1, ASR_RETRY_ATTEMPTS + 1):
        try:
            with media_path.open('rb') as media:
                data = {'model': ASR_MODEL, 'response_format': 'verbose_json', 'timestamp_granularities[]': 'segment'}
                if language:
                    data['language'] = language
                response = httpx.post(
                    endpoint,
                    headers={'Authorization': f'Bearer {ASR_API_KEY}'},
                    files={'file': (media_path.name, media, _media_content_type(media_path))},
                    data=data,
                    timeout=1800,
                )
            if response.is_success:
                if 'json' in response.headers.get('content-type', ''):
                    payload = response.json()
                    return _segments_from_verbose_json(payload), _response_text(payload)
                return _segments_from_srt(response.text), ''
            detail = response.text.strip().replace('\n', ' ')[:600]
            last_error = f'HTTP {response.status_code}' + (f': {detail}' if detail else '')
            if response.status_code not in {429, 500, 502, 503, 504}:
                break
        except httpx.HTTPError as exc:
            last_error = str(exc)
        if attempt < ASR_RETRY_ATTEMPTS:
            time.sleep(min(2 ** (attempt - 1), 4))
    raise TranscriptionError(f'ASR request failed for {media_path.name} after {ASR_RETRY_ATTEMPTS} attempt(s): {last_error}')


def _duration_seconds(media_path: Path) -> float:
    try:
        result = subprocess.run([FFMPEG_BIN, '-hide_banner', '-i', str(media_path)], capture_output=True, text=True, timeout=60, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise TranscriptionError('FFmpeg is required to segment ASR responses without timestamps') from exc
    match = re.search(r'Duration:\s*(\d{2}:\d{2}:\d{2}[.,]\d+)', result.stderr)
    if not match:
        raise TranscriptionError('Could not determine source duration for timestamp-free ASR output')
    return _seconds(match.group(1))


def _transcribe_in_chunks(video_path: Path, language: str | None) -> list[SubtitleSegment]:
    if not command_available(FFMPEG_BIN):
        raise TranscriptionError('FFmpeg is required to segment ASR responses without timestamps')
    duration = _duration_seconds(video_path)
    segments: list[SubtitleSegment] = []
    with tempfile.TemporaryDirectory(prefix='filmagent-asr-') as temp_dir:
        for start in range(0, max(1, int(duration + 0.999)), ASR_CHUNK_SECONDS):
            length = min(ASR_CHUNK_SECONDS, duration - start)
            if length <= 0:
                continue
            chunk_path = Path(temp_dir) / f'chunk-{start:08d}.mp3'
            try:
                result = subprocess.run([
                    FFMPEG_BIN, '-hide_banner', '-loglevel', 'error', '-y', '-ss', str(start), '-t', f'{length:.3f}',
                    '-i', str(video_path), '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'libmp3lame', '-b:a', '48k', str(chunk_path),
                ], capture_output=True, text=True, timeout=300, check=False)
            except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
                raise TranscriptionError('FFmpeg could not prepare an ASR audio chunk') from exc
            if result.returncode != 0 or not chunk_path.is_file() or chunk_path.stat().st_size == 0:
                raise TranscriptionError(f'FFmpeg could not prepare an ASR audio chunk: {(result.stderr or result.stdout)[-500:]}')
            chunk_segments, text = _asr_request(chunk_path, language)
            if chunk_segments:
                for item in chunk_segments:
                    segments.append(SubtitleSegment(index=len(segments) + 1, start_seconds=round(start + item.start_seconds, 3), end_seconds=round(start + item.end_seconds, 3), text=item.text))
            elif text:
                segments.append(SubtitleSegment(index=len(segments) + 1, start_seconds=float(start), end_seconds=round(start + length, 3), text=text))
    if not segments:
        raise TranscriptionError('ASR did not return transcribable text')
    return segments


def transcribe_video(video_path: Path, language: str | None = None) -> list[SubtitleSegment]:
    if not ASR_BASE_URL or not ASR_API_KEY:
        raise TranscriptionError('ASR is not configured. Set ASR_BASE_URL and ASR_API_KEY, or upload an SRT file manually.')
    if not video_path.is_file():
        raise TranscriptionError('Source video file is unavailable')
    # SenseVoice-style APIs return only text. Chunk first so each response has a usable timeline window.
    if ASR_MODEL.lower().startswith('funaudiollm/sensevoice'):
        return _transcribe_in_chunks(video_path, language)
    segments, text = _asr_request(video_path, language)
    if segments:
        return segments
    if text:
        return _transcribe_in_chunks(video_path, language)
    raise TranscriptionError('ASR response did not include timestamped segments or transcribable text')


def detect_scene_boundaries(video_path: Path, duration_seconds: float | None, threshold: float = 0.35, max_scenes: int = 400) -> list[dict]:
    if not video_path.is_file():
        raise RoughCutError('Source video file is unavailable')
    if not command_available(FFMPEG_BIN):
        raise RoughCutError('FFmpeg is unavailable')
    try:
        result = subprocess.run(
            [FFMPEG_BIN, '-hide_banner', '-i', str(video_path), '-filter:v', f"select='gt(scene,{threshold})',showinfo", '-frames:v', str(max_scenes), '-f', 'null', '-'],
            capture_output=True,
            text=True,
            timeout=1800,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RoughCutError('FFmpeg is unavailable') from exc
    except subprocess.TimeoutExpired as exc:
        raise RoughCutError('Scene detection timed out. Try a shorter video or a higher scene threshold.') from exc
    if result.returncode not in (0, 1):
        raise RoughCutError(f'Scene detection failed: {(result.stderr or result.stdout)[-700:]}')
    points = [{'index': 1, 'start_seconds': 0.0, 'score': None}]
    score_by_time = {float(match.group('time')): round(float(match.group('score')), 4) for match in re.finditer(r'pts_time:(?P<time>[\d.]+).*?scene_score=(?P<score>[\d.]+)', result.stderr)}
    for match in re.finditer(r'pts_time:(?P<time>[\d.]+)', result.stderr):
        start = float(match.group('time'))
        if start > points[-1]['start_seconds'] + 0.2:
            points.append({'index': len(points) + 1, 'start_seconds': round(start, 3), 'score': score_by_time.get(start)})
    for index, point in enumerate(points):
        point['end_seconds'] = points[index + 1]['start_seconds'] if index + 1 < len(points) else duration_seconds
    return points
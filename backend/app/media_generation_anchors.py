from __future__ import annotations

import json
import tempfile
import uuid
from pathlib import Path

from . import media_generation_revised as _impl
from .delivery import narration_beats
from .media_generation_revised import MediaGenerationError, VoiceoverSynthesisResult, generate_matched_music

FIXED_TTS_VOICE_ID = "17b9ed45-a371-49f0-a13d-62aed32f7a9f"



def _pause_after_sentence(text: str, has_following_narration: bool) -> float:
    if not has_following_narration:
        return 0.0
    ending = text.rstrip()
    if ending.endswith(("！", "？", "!", "?", "…")):
        return 0.55
    if ending.endswith(("。", ".", "；", ";")):
        return 0.42
    return 0.30
def synthesize_voiceover(
    timeline: dict,
    api_key: str,
    output_dir: Path,
    voice_id: str | None = None,
    timing_mode: str = "natural",
    min_tempo: float = 0.90,
    max_tempo: float = 1.10,
    progress_callback=None,
) -> VoiceoverSynthesisResult:
    if not _impl.command_available(_impl.FFMPEG_BIN):
        raise MediaGenerationError("FFmpeg is required for automatic voiceover synthesis")
    if timing_mode not in {"natural", "bounded"}:
        raise MediaGenerationError("Voiceover timing mode must be natural or bounded")
    if not 0 < min_tempo <= max_tempo:
        raise MediaGenerationError("Voiceover tempo bounds are invalid")
    effective_voice_id = FIXED_TTS_VOICE_ID
    if not effective_voice_id:
        raise MediaGenerationError("Configure MOSS_TTS_VOICE_ID before generating voiceover so every segment uses one fixed voice")

    beats = narration_beats(timeline)
    if not beats:
        raise MediaGenerationError("Timeline does not contain narration or original-audio beats")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"auto-voiceover-{uuid.uuid4().hex}.m4a"
    cache_dir = output_dir / "tts-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    narration_indexes = [index for index, beat in enumerate(beats, start=1) if beat.audio_mode == "narration"]
    narration_total = len(narration_indexes)
    final_narration_index = narration_indexes[-1] if narration_indexes else 0
    completed_narration = 0
    cache_hits = 0

    def report(current_segment: int, state: str) -> None:
        if progress_callback:
            progress_callback({
                "current_segment": current_segment,
                "total_segments": narration_total,
                "completed_segments": completed_narration,
                "cache_hits": cache_hits,
                "state": state,
            })

    with tempfile.TemporaryDirectory(prefix="filmagent-tts-", dir=output_dir) as temp_dir:
        temp = Path(temp_dir)
        segment_paths: list[Path] = []
        timing: list[dict] = []
        for index, beat in enumerate(beats, start=1):
            segment_path = temp / f"voice-{index:03d}.wav"
            if beat.audio_mode != "narration":
                _impl._run([
                    _impl.FFMPEG_BIN, "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", f"{beat.duration:.3f}",
                    "-c:a", "pcm_s16le", str(segment_path),
                ])
                segment_paths.append(segment_path)
                continue

            clip = {"text": beat.narration_text, "duration": beat.duration}
            # Keep source noise silent, but send both Chinese and English narration to MOSS.
            if not any("\u4e00" <= character <= "\u9fff" or "A" <= character <= "Z" or "a" <= character <= "z" or character.isdigit() for character in beat.narration_text):
                _impl._run([
                    _impl.FFMPEG_BIN, "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "0.250",
                    "-c:a", "pcm_s16le", str(segment_path),
                ])
                segment_paths.append(segment_path)
                completed_narration += 1
                report(completed_narration, "skipped_noise")
                timing.append({
                    "text": beat.narration_text,
                    "source_duration_seconds": 0.25,
                    "delivery_duration_seconds": 0.25,
                    "planned_duration_seconds": round(beat.duration, 3),
                    "tempo_ratio": 1.0,
                })
                continue
            cached_path, legacy_path = _impl._cache_paths(cache_dir, clip, effective_voice_id)
            raw_path = cached_path if cached_path.is_file() and cached_path.stat().st_size else legacy_path
            cache_hit = raw_path.is_file() and raw_path.stat().st_size > 0
            if cache_hit:
                cache_hits += 1
            else:
                report(completed_narration + 1, "requesting")
                _impl._request_audio(
                    _impl.TTS_ENDPOINT,
                    {
                        "model": _impl.TTS_MODEL,
                        "version": _impl.TTS_VERSION,
                        "input": beat.narration_text,
                        "voice_id": "17b9ed45-a371-49f0-a13d-62aed32f7a9f",
                        "response_format": "mp3",
                        "delivery_method": "audio",
                    },
                    api_key,
                    cached_path,
                )
                raw_path = cached_path
            source_duration = _impl._media_duration(raw_path)
            tempo_ratio = source_duration / beat.duration
            should_adjust = timing_mode == "bounded" and min_tempo <= tempo_ratio <= max_tempo
            delivery_duration = beat.duration if should_adjust else source_duration
            _impl._run([
                _impl.FFMPEG_BIN, "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw_path),
                "-filter:a", _impl._atempo_filters(tempo_ratio) if should_adjust else "anull",
                "-t", f"{delivery_duration:.3f}", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(segment_path),
            ])
            segment_paths.append(segment_path)
            completed_narration += 1
            report(completed_narration, "cached" if cache_hit else "completed")
            pause_after = _pause_after_sentence(beat.narration_text, index != final_narration_index)
            if pause_after:
                pause_path = temp / f"pause-{index:03d}.wav"
                _impl._run([
                    _impl.FFMPEG_BIN, "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", f"{pause_after:.3f}",
                    "-c:a", "pcm_s16le", str(pause_path),
                ])
                segment_paths.append(pause_path)
            timing.append({
                "text": beat.narration_text,
                "source_duration_seconds": round(source_duration, 3),
                "speech_duration_seconds": round(delivery_duration, 3),
                "pause_after_seconds": round(pause_after, 3),
                "delivery_duration_seconds": round(delivery_duration + pause_after, 3),
                "planned_duration_seconds": round(beat.duration, 3),
                "tempo_ratio": round(tempo_ratio if should_adjust else 1.0, 3),
            })
        concat_path = temp / "concat.txt"
        concat_path.write_text("\n".join(f"file '{path.resolve().as_posix()}'" for path in segment_paths), encoding="utf-8")
        _impl._run([_impl.FFMPEG_BIN, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_path), "-c:a", "aac", "-b:a", "192k", str(output_path)])
    total_duration = sum(item["delivery_duration_seconds"] for item in timing) + sum(beat.duration for beat in beats if beat.audio_mode != "narration")
    return VoiceoverSynthesisResult(output_path, round(total_duration, 3), timing)


def synthesize_aligned_voiceover(timeline, api_key, output_dir, voice_id=None, progress_callback=None):
    result = synthesize_voiceover(timeline, api_key, output_dir, voice_id, timing_mode="natural", progress_callback=progress_callback)
    result.audio_path.with_suffix(".timing.json").write_text(
        json.dumps({"mode": "natural", "beats": result.timing}, ensure_ascii=False),
        encoding="utf-8",
    )
    return result.audio_path, result.duration_seconds


command_available = _impl.command_available
_media_duration = _impl._media_duration
_run = _impl._run
_request_audio = _impl._request_audio
_atempo_filters = _impl._atempo_filters
_timeline_clips = _impl._timeline_clips
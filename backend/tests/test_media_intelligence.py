from pathlib import Path

import pytest

from app import media_intelligence
from app.schemas import SubtitleSegment


def test_timestamp_free_asr_chunks_use_chunk_windows(monkeypatch, tmp_path):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    monkeypatch.setattr(media_intelligence, "ASR_CHUNK_SECONDS", 60)
    monkeypatch.setattr(media_intelligence, "command_available", lambda command: True)
    monkeypatch.setattr(media_intelligence, "_duration_seconds", lambda path: 125.0)

    def fake_run(arguments, **kwargs):
        Path(arguments[-1]).write_bytes(b"audio")
        return type("Result", (), {"returncode": 0, "stderr": "", "stdout": ""})()

    calls = []

    def fake_asr(chunk_path, language):
        calls.append(chunk_path.name)
        return [], f"chunk {len(calls)}"

    monkeypatch.setattr(media_intelligence.subprocess, "run", fake_run)
    monkeypatch.setattr(media_intelligence, "_asr_request", fake_asr)

    segments = media_intelligence._transcribe_in_chunks(source, "zh")

    assert [(item.start_seconds, item.end_seconds, item.text) for item in segments] == [
        (0.0, 60.0, "chunk 1"),
        (60.0, 120.0, "chunk 2"),
        (120.0, 125.0, "chunk 3"),
    ]

def test_auto_language_omits_language_field(monkeypatch, tmp_path):
    source = tmp_path / "speech.mp3"
    source.write_bytes(b"audio")
    sent = {}

    def fake_post(endpoint, headers, files, data, timeout):
        sent.update(data)
        return type("Response", (), {
            "is_success": True,
            "headers": {"content-type": "application/json"},
            "json": lambda self: {"segments": [{"start": 0, "end": 1, "text": "hello"}]},
        })()

    monkeypatch.setattr(media_intelligence.httpx, "post", fake_post)
    media_intelligence._asr_request(source, None)
    assert "language" not in sent

def test_scene_detection_timeout_has_actionable_error(monkeypatch, tmp_path):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    monkeypatch.setattr(media_intelligence, "command_available", lambda command: True)

    def fake_run(*_args, **_kwargs):
        raise media_intelligence.subprocess.TimeoutExpired("ffmpeg", 1800)

    monkeypatch.setattr(media_intelligence.subprocess, "run", fake_run)

    with pytest.raises(media_intelligence.RoughCutError, match="Scene detection timed out"):
        media_intelligence.detect_scene_boundaries(source, 60.0)
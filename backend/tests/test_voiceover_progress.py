from pathlib import Path

from app import media_generation


def test_voiceover_reports_each_narration_segment(monkeypatch, tmp_path):
    monkeypatch.setattr(media_generation, "command_available", lambda command: True)
    monkeypatch.setattr(media_generation, "_media_duration", lambda path: 1.0)
    monkeypatch.setattr(media_generation, "_run", lambda args, timeout=900: Path(args[-1]).write_bytes(b"audio"))
    calls = []
    progress = []

    def fake_request(endpoint, payload, api_key, output_path):
        calls.append(payload["input"])
        Path(output_path).write_bytes(b"audio")

    monkeypatch.setattr(media_generation, "_request_audio", fake_request)
    timeline = {
        "clips": [
            {"order": 1, "start_seconds": 0, "end_seconds": 4, "narration_text": "第一段。", "audio_mode": "narration"},
            {"order": 2, "start_seconds": 4, "end_seconds": 8, "narration_text": "第二段。", "audio_mode": "narration"},
        ]
    }
    media_generation.synthesize_aligned_voiceover(timeline, "key", tmp_path, progress_callback=progress.append)
    assert calls == ["第一段。", "第二段。"]
    assert progress[-1]["completed_segments"] == 2
    assert progress[-1]["total_segments"] == 2


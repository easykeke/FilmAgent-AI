from pathlib import Path

from app import media_generation


def test_voiceover_reuses_cached_segments(monkeypatch, tmp_path):
    monkeypatch.setattr(media_generation, "command_available", lambda command: True)
    monkeypatch.setattr(media_generation, "_media_duration", lambda path: 1.0)
    monkeypatch.setattr(media_generation, "_run", lambda args, timeout=900: Path(args[-1]).write_bytes(b"audio"))
    calls = []

    def fake_request(endpoint, payload, api_key, output_path):
        calls.append(payload["input"])
        Path(output_path).write_bytes(b"audio")

    monkeypatch.setattr(media_generation, "_request_audio", fake_request)
    timeline = {"clips": [{"order": 1, "start_seconds": 0, "end_seconds": 4, "narration_text": "第一句。", "narration_section": "开场"}]}
    media_generation.synthesize_aligned_voiceover(timeline, "key", tmp_path)
    media_generation.synthesize_aligned_voiceover(timeline, "key", tmp_path)
    assert calls == ["第一句。"]
from pathlib import Path

from app import media_generation
from app.delivery import narration_beats


def test_original_anchor_is_excluded_from_tts_and_uses_its_own_caption():
    timeline = {
        "clips": [
            {"order": 1, "start_seconds": 0, "end_seconds": 4, "narration_text": "旁白第一句。", "narration_section": "开场", "audio_mode": "narration"},
            {"order": 2, "start_seconds": 20, "end_seconds": 24, "narration_text": "不会被朗读。", "narration_section": "爆点", "audio_mode": "original_anchor", "original_audio_caption": "原片关键台词。"},
        ]
    }
    beats = narration_beats(timeline)
    assert [beat.audio_mode for beat in beats] == ["narration", "original_anchor"]
    assert beats[1].subtitle_text == "原片关键台词。"


def test_original_anchor_creates_silence_in_voiceover_track(monkeypatch, tmp_path):
    monkeypatch.setattr(media_generation, "command_available", lambda command: True)
    monkeypatch.setattr(media_generation, "_media_duration", lambda path: 2.0)
    commands = []

    def fake_run(args, timeout=900):
        commands.append(args)
        Path(args[-1]).write_bytes(b"audio")

    def fake_request(endpoint, payload, api_key, output_path):
        Path(output_path).write_bytes(b"audio")

    monkeypatch.setattr(media_generation, "_run", fake_run)
    monkeypatch.setattr(media_generation, "_request_audio", fake_request)
    result = media_generation.synthesize_voiceover(
        {"clips": [
            {"order": 1, "start_seconds": 0, "end_seconds": 4, "narration_text": "旁白第一句。", "narration_section": "开场", "audio_mode": "narration"},
            {"order": 2, "start_seconds": 8, "end_seconds": 11, "narration_text": "不朗读。", "narration_section": "爆点", "audio_mode": "original_anchor"},
        ]},
        "key",
        tmp_path,
    )
    assert result.duration_seconds == 5.0
    assert len(result.timing) == 1
    assert any("anullsrc=r=48000:cl=mono" in " ".join(command) for command in commands)


def test_non_chinese_noise_uses_silence_without_tts_request(monkeypatch, tmp_path):
    monkeypatch.setattr(media_generation, "command_available", lambda command: True)
    monkeypatch.setattr(media_generation, "_media_duration", lambda path: 1.0)
    requests = []

    def fake_run(args, timeout=900):
        Path(args[-1]).write_bytes(b"audio")

    def fake_request(endpoint, payload, api_key, output_path):
        requests.append(payload["input"])
        Path(output_path).write_bytes(b"audio")

    monkeypatch.setattr(media_generation, "_run", fake_run)
    monkeypatch.setattr(media_generation, "_request_audio", fake_request)
    result = media_generation.synthesize_voiceover(
        {"clips": [
            {"order": 1, "start_seconds": 0, "end_seconds": 1, "narration_text": "\u0104\u0141", "audio_mode": "narration"},
            {"order": 2, "start_seconds": 1, "end_seconds": 3, "narration_text": "正常旁白。", "audio_mode": "narration"},
        ]},
        "key",
        tmp_path,
    )
    assert requests == ["正常旁白。"]
    assert result.timing[0]["delivery_duration_seconds"] == 0.25
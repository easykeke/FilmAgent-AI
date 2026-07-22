from pathlib import Path

from app import media_generation


def test_moss_tts_uses_openai_compatible_speech_payload(monkeypatch, tmp_path):
    monkeypatch.setattr(media_generation, "command_available", lambda command: True)
    monkeypatch.setattr(media_generation, "_media_duration", lambda path: 1.0)
    monkeypatch.setattr(media_generation, "_run", lambda args, timeout=900: Path(args[-1]).write_bytes(b"audio"))
    payloads = []

    def fake_request(endpoint, payload, api_key, output_path):
        payloads.append(payload)
        Path(output_path).write_bytes(b"audio")

    monkeypatch.setattr(media_generation, "_request_audio", fake_request)
    media_generation.synthesize_aligned_voiceover(
        {"clips": [{"order": 1, "start_seconds": 0, "end_seconds": 4, "narration_text": "English and 中文 narration."}]},
        "moss-key",
        tmp_path,
        "voice-001",
    )

    assert payloads == [{
        "model": "moss-tts",
        "version": "flash-20260626",
        "input": "English and 中文 narration.",
        "voice_id": "17b9ed45-a371-49f0-a13d-62aed32f7a9f",
        "response_format": "mp3",
        "delivery_method": "audio",
    }]

def test_voiceover_forces_the_configured_voice_id_for_every_segment(monkeypatch, tmp_path):
    fixed_voice_id = "17b9ed45-a371-49f0-a13d-62aed32f7a9f"
    monkeypatch.setattr(media_generation, "command_available", lambda command: True)
    monkeypatch.setattr(media_generation._anchors._impl, "TTS_VOICE_ID", fixed_voice_id)
    monkeypatch.setattr(media_generation, "_media_duration", lambda path: 1.0)
    monkeypatch.setattr(media_generation, "_run", lambda args, timeout=900: Path(args[-1]).write_bytes(b"audio"))
    payloads = []

    def fake_request(_endpoint, payload, _api_key, output_path):
        payloads.append(payload)
        Path(output_path).write_bytes(b"audio")

    monkeypatch.setattr(media_generation, "_request_audio", fake_request)
    media_generation.synthesize_aligned_voiceover(
        {"clips": [
            {"order": 1, "start_seconds": 0, "end_seconds": 4, "narration_text": "first"},
            {"order": 2, "start_seconds": 4, "end_seconds": 8, "narration_text": "second"},
        ]},
        "moss-key",
        tmp_path,
        "another-voice-id",
    )
    assert [payload["voice_id"] for payload in payloads] == [fixed_voice_id, fixed_voice_id]

def test_tts_request_body_contains_the_literal_fixed_voice_id(monkeypatch, tmp_path):
    fixed_voice_id = "17b9ed45-a371-49f0-a13d-62aed32f7a9f"
    monkeypatch.setattr(media_generation, "command_available", lambda command: True)
    monkeypatch.setattr(media_generation, "_media_duration", lambda path: 1.0)
    monkeypatch.setattr(media_generation, "_run", lambda args, timeout=900: Path(args[-1]).write_bytes(b"audio"))
    payloads = []

    def fake_request(_endpoint, payload, _api_key, output_path):
        payloads.append(payload)
        Path(output_path).write_bytes(b"audio")

    monkeypatch.setattr(media_generation, "_request_audio", fake_request)
    media_generation.synthesize_aligned_voiceover(
        {"clips": [{"order": 1, "start_seconds": 0, "end_seconds": 4, "narration_text": "fixed voice"}]},
        "moss-key",
        tmp_path,
        "ignored-client-voice",
    )
    assert payloads[0]["voice_id"] == fixed_voice_id

def test_voiceover_inserts_real_pause_between_sentences(monkeypatch, tmp_path):
    monkeypatch.setattr(media_generation, "command_available", lambda command: True)
    monkeypatch.setattr(media_generation, "_media_duration", lambda path: 1.0)
    commands = []

    def fake_run(args, timeout=900):
        commands.append(args)
        Path(args[-1]).write_bytes(b"audio")

    def fake_request(_endpoint, _payload, _api_key, output_path):
        Path(output_path).write_bytes(b"audio")

    monkeypatch.setattr(media_generation, "_run", fake_run)
    monkeypatch.setattr(media_generation, "_request_audio", fake_request)
    result = media_generation.synthesize_voiceover(
        {"clips": [{"order": 1, "start_seconds": 0, "end_seconds": 6, "narration_text": "\u7b2c\u4e00\u53e5\u3002\u7b2c\u4e8c\u53e5\u3002"}]},
        "moss-key",
        tmp_path,
    )
    assert result.timing[0]["pause_after_seconds"] == 0.42
    assert result.timing[0]["delivery_duration_seconds"] == 1.42
    assert result.timing[1]["pause_after_seconds"] == 0.0
    assert any("pause-001.wav" in " ".join(command) for command in commands)
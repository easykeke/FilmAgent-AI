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
    timeline = {
        "clips": [{
            "order": 1,
            "start_seconds": 0,
            "end_seconds": 4,
            "narration_text": "\u7b2c\u4e00\u53e5\u3002",
            "narration_section": "\u5f00\u573a",
        }]
    }

    media_generation.synthesize_aligned_voiceover(timeline, "key", tmp_path)
    media_generation.synthesize_aligned_voiceover(timeline, "key", tmp_path)

    assert calls == ["\u7b2c\u4e00\u53e5\u3002"]


def test_music_request_uses_minimax_instrumental_contract(monkeypatch, tmp_path):
    monkeypatch.setattr(media_generation, "command_available", lambda command: True)
    monkeypatch.setattr(media_generation, "_run", lambda args, timeout=900: Path(args[-1]).write_bytes(b"audio"))
    payloads = []

    def fake_request(endpoint, payload, api_key, output_path):
        payloads.append(payload)
        Path(output_path).write_bytes(b"audio")

    monkeypatch.setattr(media_generation, "_request_audio", fake_request)

    output, duration = media_generation.generate_matched_music("restrained cinematic music", 75, "key", tmp_path)

    assert output.is_file()
    assert duration == 75
    assert payloads == [{
        "model": "music-2.6",
        "prompt": "restrained cinematic music",
        "is_instrumental": True,
        "stream": False,
        "output_format": "url",
        "audio_setting": {"format": "mp3", "sample_rate": 44100, "bitrate": 256000},
        "aigc_watermark": False,
    }]
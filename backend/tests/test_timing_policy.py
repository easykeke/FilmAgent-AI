from pathlib import Path

from app import media_generation
from app.timing import assess_narration_timing


def test_sparse_script_is_flagged_without_recommending_slow_speech():
    assessment = assess_narration_timing(["解说文案" * 400], 720)
    assert assessment.status == "too_sparse"
    assert assessment.recommended_duration_seconds < 720
    assert assessment.characters_per_second < 3.8


def test_balanced_script_is_accepted_for_its_target_duration():
    assessment = assess_narration_timing(["解说文案" * 800], 720)
    assert assessment.status == "balanced"
    assert 3.8 <= assessment.characters_per_second <= 4.8


def test_natural_voiceover_never_applies_tempo_change(monkeypatch, tmp_path):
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
        {"clips": [{"order": 1, "start_seconds": 0, "end_seconds": 8, "narration_text": "一句自然语速旁白。", "narration_section": "开场"}]},
        "key",
        tmp_path,
        timing_mode="natural",
    )
    assert result.duration_seconds == 2.0
    assert result.timing[0]["tempo_ratio"] == 1.0
    assert all("atempo" not in " ".join(command) for command in commands)


def test_bounded_voiceover_only_adjusts_inside_tempo_window(monkeypatch, tmp_path):
    monkeypatch.setattr(media_generation, "command_available", lambda command: True)
    monkeypatch.setattr(media_generation, "_media_duration", lambda path: 9.0)
    commands = []

    def fake_run(args, timeout=900):
        commands.append(args)
        Path(args[-1]).write_bytes(b"audio")

    def fake_request(endpoint, payload, api_key, output_path):
        Path(output_path).write_bytes(b"audio")

    monkeypatch.setattr(media_generation, "_run", fake_run)
    monkeypatch.setattr(media_generation, "_request_audio", fake_request)
    result = media_generation.synthesize_voiceover(
        {"clips": [{"order": 1, "start_seconds": 0, "end_seconds": 4, "narration_text": "一句超出微调范围的旁白。", "narration_section": "开场"}]},
        "key",
        tmp_path,
        timing_mode="bounded",
    )
    assert result.duration_seconds == 9.0
    assert result.timing[0]["tempo_ratio"] == 1.0
    assert all("atempo" not in " ".join(command) for command in commands)

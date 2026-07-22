from pathlib import Path

from app import rendering_anchors, video_legacy


def test_inspect_video_decodes_ffmpeg_output_as_utf8(monkeypatch, tmp_path):
    source = Path(tmp_path) / "source.mp4"
    source.write_bytes(b"video")
    calls = []

    def fake_run(arguments, **kwargs):
        calls.append(kwargs)
        return type("Result", (), {
            "returncode": 1,
            "stdout": "",
            "stderr": "Duration: 00:00:01.25, bitrate: 1 kb/s\nStream #0:0: Video: h264, 1280x720,",
        })()

    monkeypatch.setattr(video_legacy, "command_available", lambda command: command == video_legacy.FFMPEG_BIN)
    monkeypatch.setattr(video_legacy.subprocess, "run", fake_run)

    metadata = video_legacy.inspect_video(source)

    assert metadata.duration_seconds == 1.25
    assert (metadata.width, metadata.height) == (1280, 720)
    assert calls[0]["encoding"] == "utf-8"
    assert calls[0]["errors"] == "replace"


def test_final_render_process_uses_utf8_with_replacement(monkeypatch):
    captured = {}

    def fake_run(arguments, **kwargs):
        captured.update(kwargs)
        return type("Result", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(rendering_anchors.subprocess, "run", fake_run)

    rendering_anchors._run(["ffmpeg", "-version"])

    assert captured["encoding"] == "utf-8"
    assert captured["errors"] == "replace"

import base64
from pathlib import Path

import httpx
import pytest

from app.media_generation_revised import MediaGenerationError
from app.media_response_parser import write_response_audio


def response(payload):
    return httpx.Response(200, headers={"content-type": "application/json"}, json=payload, request=httpx.Request("POST", "https://example.test"))


def test_parser_accepts_nested_moreai_audio_url(monkeypatch, tmp_path):
    monkeypatch.setattr("app.media_response_parser.httpx.get", lambda *args, **kwargs: httpx.Response(200, content=b"audio", request=httpx.Request("GET", "https://cdn.test/audio.mp3")))
    output = Path(tmp_path) / "audio.mp3"
    write_response_audio(response({"data": {"audio": {"download_url": "https://cdn.test/audio.mp3"}}}), output, "key")
    assert output.read_bytes() == b"audio"


def test_parser_accepts_nested_base64_content(tmp_path):
    output = Path(tmp_path) / "audio.mp3"
    encoded = base64.b64encode(b"audio").decode()
    write_response_audio(response({"output": {"audio_content": encoded}}), output, "key")
    assert output.read_bytes() == b"audio"


def test_parser_reports_safe_response_shape_when_no_audio_is_present(tmp_path):
    with pytest.raises(MediaGenerationError, match=r"response shape: \{request_id,status\}"):
        write_response_audio(response({"request_id": "masked", "status": "success"}), Path(tmp_path) / "audio.mp3", "key")

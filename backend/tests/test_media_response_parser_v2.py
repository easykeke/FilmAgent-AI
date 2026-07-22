import base64
from pathlib import Path

import httpx
import pytest

from app.media_generation_revised import MediaGenerationError
from app.media_response_parser_v2 import write_response_audio


def response(payload):
    return httpx.Response(200, headers={"content-type": "application/json"}, json=payload, request=httpx.Request("POST", "https://example.test"))


def test_v2_parser_accepts_nested_moreai_audio_url(monkeypatch, tmp_path):
    monkeypatch.setattr("app.media_response_parser_v2.httpx.get", lambda *args, **kwargs: httpx.Response(200, content=b"audio", request=httpx.Request("GET", "https://cdn.test/audio.mp3")))
    output = Path(tmp_path) / "audio.mp3"
    write_response_audio(response({"data": {"audio": {"download_url": "https://cdn.test/audio.mp3"}}}), output, "key")
    assert output.read_bytes() == b"audio"


def test_v2_parser_accepts_nested_base64_content(tmp_path):
    output = Path(tmp_path) / "audio.mp3"
    encoded = base64.b64encode(b"audio").decode()
    write_response_audio(response({"output": {"audio_content": encoded}}), output, "key")
    assert output.read_bytes() == b"audio"


def test_v2_parser_decodes_minimax_data_audio_hex(tmp_path):
    output = Path(tmp_path) / "audio.mp3"
    write_response_audio(response({"data": {"audio": b"audio".hex()}, "base_resp": {"status_code": 0, "status_msg": "success"}}), output, "key")
    assert output.read_bytes() == b"audio"

def test_v2_parser_does_not_mistake_request_id_for_audio(tmp_path):
    with pytest.raises(MediaGenerationError, match=r"response shape: \{request_id,status\}"):
        write_response_audio(response({"request_id": "masked", "status": "success"}), Path(tmp_path) / "audio.mp3", "key")


def test_v2_parser_includes_safe_provider_error_detail(tmp_path):
    payload = {"data": {}, "extra_info": {}, "trace_id": "masked", "base_resp": {"status_code": 2013, "status_msg": "invalid output_format"}}
    with pytest.raises(MediaGenerationError, match=r"provider detail: 2013 invalid output_format"):
        write_response_audio(response(payload), Path(tmp_path) / "audio.mp3", "key")

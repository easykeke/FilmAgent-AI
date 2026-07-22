from pathlib import Path

import httpx
import pytest

from app import media_generation_network


def test_network_timeout_explains_recovery_and_cache(monkeypatch, tmp_path):
    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            raise httpx.ConnectTimeout("timed out")

    monkeypatch.setattr(media_generation_network.httpx, "Client", Client)
    monkeypatch.setattr(media_generation_network.time, "sleep", lambda seconds: None)
    with pytest.raises(media_generation_network._impl.MediaGenerationError) as exc:
        media_generation_network._request_audio("https://example.invalid", {}, "key", Path(tmp_path) / "audio.mp3")
    message = str(exc.value)
    assert "TTS request failed after 5 attempts" in message
    assert "Cached voice segments are preserved" in message


def test_safety_block_fails_once_with_an_actionable_message(monkeypatch, tmp_path):
    calls = 0

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            nonlocal calls
            calls += 1
            return httpx.Response(
                403,
                json={"error": {"code": "safety_guardrail_blocked"}},
                request=httpx.Request("POST", "https://example.test"),
            )

    monkeypatch.setattr(media_generation_network.httpx, "Client", Client)
    with pytest.raises(media_generation_network._impl.MediaGenerationError) as exc:
        media_generation_network._request_audio("https://example.test", {}, "key", Path(tmp_path) / "audio.mp3")

    assert calls == 1
    assert "blocked this narration segment" in str(exc.value)
    assert "neutral wording" in str(exc.value)
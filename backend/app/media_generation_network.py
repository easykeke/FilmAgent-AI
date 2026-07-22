from __future__ import annotations

import time

import httpx

from . import media_generation_anchors as _impl


def _request_audio(endpoint: str, payload: dict, api_key: str, output_path) -> None:
    last_error = ""
    timeout = httpx.Timeout(connect=20.0, read=600.0, write=60.0, pool=60.0)
    for attempt in range(1, 6):
        try:
            with httpx.Client(timeout=timeout, headers={"Connection": "close"}, trust_env=True) as client:
                response = client.post(endpoint, headers={"Authorization": f"Bearer {api_key}", "Connection": "close"}, json=payload)
            if response.is_success:
                _impl._impl._write_response_audio(response, output_path, api_key)
                if output_path.is_file() and output_path.stat().st_size > 0:
                    return
                last_error = "Media API returned an empty audio file"
            else:
                last_error = f"HTTP {response.status_code}: {response.text[:500]}"
                if response.status_code == 403 and "safety_guardrail_blocked" in response.text:
                    raise _impl.MediaGenerationError(
                        "The TTS provider blocked this narration segment under its safety policy (HTTP 403). "
                        "Edit the narration for this segment to neutral wording and retry. "
                        "Cached voice segments are preserved; retrying will only request missing segments."
                    )
                if response.status_code not in {429, 500, 502, 503, 504}:
                    break
        except httpx.ConnectTimeout:
            last_error = "HTTPS connection to MoreAI timed out"
        except httpx.ConnectError as exc:
            last_error = f"HTTPS connection to MoreAI failed: {exc}"
        except httpx.HTTPError as exc:
            last_error = str(exc)
        if attempt < 5:
            time.sleep(min(3 * (2 ** (attempt - 1)), 30))
    raise _impl.MediaGenerationError(
        "TTS request failed after 5 attempts. "
        f"{last_error}. Check the configured TTS endpoint and HTTP(S)_PROXY settings. "
        "Cached voice segments are preserved; retrying will only request missing segments."
    )

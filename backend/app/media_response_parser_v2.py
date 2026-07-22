from __future__ import annotations

import base64
import binascii
import json
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .media_generation_revised import MediaGenerationError


_AUDIO_KEYS = (
    "audio_url", "download_url", "file_url", "audio_file", "audio_data",
    "audio_content", "audio_base64", "base64", "binary", "content", "url",
)
_WRAPPER_KEYS = ("data", "output", "result", "response", "payload", "audio", "files", "choices")


def _audio_bytes(value: str) -> bytes:
    value = value.strip()
    if value.startswith("data:") and "," in value:
        value = value.split(",", 1)[1]
    compact = "".join(value.split())
    if len(compact) >= 2 and len(compact) % 2 == 0:
        try:
            return bytes.fromhex(compact)
        except ValueError:
            pass
    try:
        return base64.b64decode(compact, validate=True)
    except binascii.Error as exc:
        raise MediaGenerationError("Media API returned an unsupported audio payload") from exc


def _find_media_value(payload: object) -> str | None:
    if isinstance(payload, str):
        return payload.strip() or None
    if isinstance(payload, list):
        for item in payload:
            found = _find_media_value(item)
            if found:
                return found
        return None
    if not isinstance(payload, dict):
        return None
    for key in _AUDIO_KEYS:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value
    for key in _WRAPPER_KEYS:
        found = _find_media_value(payload.get(key))
        if found:
            return found
    return None


def _shape(value: object) -> str:
    if isinstance(value, dict):
        return "{" + ",".join(str(key) for key in list(value)[:12]) + "}"
    if isinstance(value, list):
        return f"list[{len(value)}]"
    return type(value).__name__


def _provider_error(payload: object) -> str | None:
    if not isinstance(payload, dict):
        return None
    base = payload.get("base_resp") or payload.get("error")
    if isinstance(base, dict):
        parts = [base.get(key) for key in ("status_code", "code", "status_msg", "status_message", "message", "msg", "error_message")]
        detail = " ".join(str(part) for part in parts if part not in (None, ""))
        return detail or None
    if isinstance(base, str) and base.strip():
        return base.strip()
    return None


def write_response_audio(response: httpx.Response, output_path: Path, api_key: str) -> None:
    content_type = response.headers.get("content-type", "").lower()
    if "json" not in content_type:
        output_path.write_bytes(response.content)
        return
    try:
        payload = response.json()
    except json.JSONDecodeError as exc:
        raise MediaGenerationError("Media API returned invalid JSON") from exc
    value = _find_media_value(payload)
    if not value:
        provider_error = _provider_error(payload)
        detail = f"; provider detail: {provider_error}" if provider_error else ""
        raise MediaGenerationError(f"Media API response did not include audio data or a download URL (response shape: {_shape(payload)}){detail}")
    if urlparse(value).scheme in {"http", "https"}:
        try:
            downloaded = httpx.get(value, headers={"Authorization": f"Bearer {api_key}"}, timeout=300)
            downloaded.raise_for_status()
        except httpx.HTTPError as exc:
            raise MediaGenerationError(f"Could not download generated audio: {exc}") from exc
        output_path.write_bytes(downloaded.content)
        return
    output_path.write_bytes(_audio_bytes(value))

from __future__ import annotations

import ipaddress
import re
import shutil
import socket
import subprocess
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from .config import FFMPEG_BIN, HLS_IMPORT_TIMEOUT_SECONDS, HLS_NETWORK_TIMEOUT_MICROSECONDS, MAX_UPLOAD_BYTES


class RemoteImportError(RuntimeError):
    pass


ALLOWED_CONTENT_TYPES = {"video/mp4", "video/quicktime", "video/x-matroska", "video/webm", "video/x-msvideo", "application/octet-stream"}
HLS_CONTENT_TYPES = {"application/vnd.apple.mpegurl", "application/x-mpegurl", "application/mpegurl", "audio/mpegurl", "audio/x-mpegurl"}
ALLOWED_SUFFIXES = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}
HLS_MANIFEST_MAX_BYTES = 4 * 1024 * 1024
HLS_MAX_PLAYLISTS = 16


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise RemoteImportError("Only absolute http(s) video URLs are supported")
    if parsed.username or parsed.password:
        raise RemoteImportError("URLs containing credentials are not accepted")
    hostname = parsed.hostname.lower()
    if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith(".local"):
        raise RemoteImportError("Local network URLs are not accepted")
    try:
        addresses = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise RemoteImportError("Unable to resolve the video host") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise RemoteImportError("Private, loopback, or reserved network addresses are not accepted")


def _media_type(content_type: str | None) -> str:
    return (content_type or "").split(";", 1)[0].lower()


def _is_hls_playlist(url: str, content_type: str | None) -> bool:
    return _media_type(content_type) in HLS_CONTENT_TYPES or Path(urlparse(url).path).suffix.lower() == ".m3u8"


def _suffix_from_response(url: str, content_type: str | None) -> str:
    suffix = Path(urlparse(url).path).suffix.lower()
    if suffix in ALLOWED_SUFFIXES:
        return suffix
    mapping = {"video/mp4": ".mp4", "video/quicktime": ".mov", "video/x-matroska": ".mkv", "video/webm": ".webm", "video/x-msvideo": ".avi"}
    return mapping.get(_media_type(content_type), ".mp4")


def _read_hls_manifest(client: httpx.Client, url: str) -> tuple[str, str]:
    current_url = url
    for _ in range(4):
        _validate_url(current_url)
        with client.stream("GET", current_url) as response:
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location")
                if not location:
                    raise RemoteImportError("HLS playlist redirect did not include a location")
                current_url = str(httpx.URL(current_url).join(location))
                continue
            response.raise_for_status()
            if not _is_hls_playlist(current_url, response.headers.get("content-type")):
                raise RemoteImportError("HLS URL did not return a playlist")
            payload = bytearray()
            for chunk in response.iter_bytes(64 * 1024):
                payload.extend(chunk)
                if len(payload) > HLS_MANIFEST_MAX_BYTES:
                    raise RemoteImportError("HLS playlist exceeds the configured size limit")
            manifest = payload.decode("utf-8-sig", errors="replace")
            if not manifest.lstrip().startswith("#EXTM3U"):
                raise RemoteImportError("HLS URL did not return a valid M3U8 playlist")
            return current_url, manifest
    raise RemoteImportError("Too many redirects while downloading the HLS playlist")


def _hls_references(manifest_url: str, manifest: str) -> tuple[set[str], set[str]]:
    references: set[str] = set()
    nested_playlists: set[str] = set()
    expects_variant_uri = False
    for raw_line in manifest.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        attribute_uris = [match.group(1) or match.group(2) for match in re.finditer(r'URI=(?:"([^"]+)"|([^,\s]+))', line)]
        for uri in attribute_uris:
            resolved = urljoin(manifest_url, uri)
            _validate_url(resolved)
            references.add(resolved)
            if line.startswith(("#EXT-X-MEDIA:", "#EXT-X-I-FRAME-STREAM-INF:")):
                nested_playlists.add(resolved)
        if line.startswith("#EXT-X-STREAM-INF:"):
            expects_variant_uri = True
            continue
        if not line.startswith("#"):
            resolved = urljoin(manifest_url, line)
            _validate_url(resolved)
            references.add(resolved)
            if expects_variant_uri:
                nested_playlists.add(resolved)
            expects_variant_uri = False
    return references, nested_playlists


def _validate_hls_playlist_tree(client: httpx.Client, url: str) -> None:
    pending = [url]
    visited: set[str] = set()
    while pending:
        playlist_url = pending.pop()
        if playlist_url in visited:
            continue
        if len(visited) >= HLS_MAX_PLAYLISTS:
            raise RemoteImportError("HLS playlist has too many nested variants")
        resolved_url, manifest = _read_hls_manifest(client, playlist_url)
        visited.add(resolved_url)
        _, nested_playlists = _hls_references(resolved_url, manifest)
        is_vod = "#EXT-X-ENDLIST" in manifest or "#EXT-X-PLAYLIST-TYPE:VOD" in manifest.upper()
        if not nested_playlists and not is_vod:
            raise RemoteImportError("Live HLS streams are not supported. Use a completed VOD playlist that includes #EXT-X-ENDLIST or #EXT-X-PLAYLIST-TYPE:VOD.")
        pending.extend(item for item in nested_playlists if item not in visited)


def _ffmpeg_detail(value: str | bytes | None) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    return (value or "unknown FFmpeg error").strip().replace("\n", " ")[-600:]


def _download_hls_video(url: str, destination_stem: Path) -> tuple[Path, str, str]:
    if not (Path(FFMPEG_BIN).is_file() or shutil.which(FFMPEG_BIN)):
        raise RemoteImportError("FFmpeg is required to import an HLS (.m3u8) video")
    output_path = destination_stem.with_suffix(".mp4")
    arguments = [
        FFMPEG_BIN,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-rw_timeout",
        str(HLS_NETWORK_TIMEOUT_MICROSECONDS),
        "-reconnect",
        "1",
        "-reconnect_streamed",
        "1",
        "-reconnect_delay_max",
        "5",
        "-user_agent",
        "FilmAgent/1.0 Remote Import",
        "-protocol_whitelist",
        "file,http,https,tcp,tls,crypto",
        "-i",
        url,
        "-map",
        "0:v:0?",
        "-map",
        "0:a?",
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    try:
        result = subprocess.run(arguments, capture_output=True, text=True, timeout=HLS_IMPORT_TIMEOUT_SECONDS, check=False)
    except FileNotFoundError as exc:
        raise RemoteImportError("FFmpeg is required to import an HLS (.m3u8) video") from exc
    except subprocess.TimeoutExpired as exc:
        output_path.unlink(missing_ok=True)
        raise RemoteImportError(f"HLS import exceeded {HLS_IMPORT_TIMEOUT_SECONDS} seconds: {_ffmpeg_detail(exc.stderr or exc.stdout)}") from exc
    if result.returncode != 0 or not output_path.is_file() or output_path.stat().st_size == 0:
        output_path.unlink(missing_ok=True)
        raise RemoteImportError(f"Could not import HLS video: {_ffmpeg_detail(result.stderr or result.stdout)}")
    filename = f"{Path(urlparse(url).path).stem or 'hls-video'}.mp4"
    return output_path, filename, "video/mp4"


def download_remote_video(url: str, destination_stem: Path) -> tuple[Path, str, str | None]:
    _validate_url(url)
    try:
        with httpx.Client(follow_redirects=False, timeout=httpx.Timeout(connect=15, read=60, write=60, pool=60), headers={"User-Agent": "FilmAgent/1.0 Remote Import"}) as client:
            current_url = url
            for _ in range(4):
                _validate_url(current_url)
                with client.stream("GET", current_url) as response:
                    if response.status_code in {301, 302, 303, 307, 308}:
                        location = response.headers.get("location")
                        if not location:
                            raise RemoteImportError("Video URL redirect did not include a location")
                        current_url = str(httpx.URL(current_url).join(location))
                        continue
                    response.raise_for_status()
                    content_type = response.headers.get("content-type")
                    if _is_hls_playlist(current_url, content_type):
                        response.close()
                        _validate_hls_playlist_tree(client, current_url)
                        return _download_hls_video(current_url, destination_stem)
                    media_type = _media_type(content_type)
                    if media_type and media_type not in ALLOWED_CONTENT_TYPES:
                        raise RemoteImportError(f"Remote URL did not return a supported video content type: {media_type}")
                    content_length = response.headers.get("content-length")
                    if content_length and int(content_length) > MAX_UPLOAD_BYTES:
                        raise RemoteImportError("Remote video exceeds the configured upload size limit")
                    suffix = _suffix_from_response(current_url, content_type)
                    destination = destination_stem.with_suffix(suffix)
                    total = 0
                    try:
                        with destination.open("wb") as output:
                            for chunk in response.iter_bytes(1024 * 1024):
                                total += len(chunk)
                                if total > MAX_UPLOAD_BYTES:
                                    raise RemoteImportError("Remote video exceeds the configured upload size limit")
                                output.write(chunk)
                        filename = Path(urlparse(current_url).path).name or destination.name
                        return destination, filename, content_type
                    except Exception:
                        destination.unlink(missing_ok=True)
                        raise
            raise RemoteImportError("Too many redirects while downloading remote video")
    except httpx.HTTPError as exc:
        raise RemoteImportError(f"Could not download remote video: {exc}") from exc






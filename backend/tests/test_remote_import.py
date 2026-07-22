from pathlib import Path

from app import remote_import


def test_download_remote_video_streams_response_to_disk(monkeypatch, tmp_path):
    class Response:
        status_code = 200
        headers = {"content-type": "video/mp4"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def raise_for_status(self):
            return None

        def iter_bytes(self, chunk_size):
            assert chunk_size == 1024 * 1024
            return iter((b"video", b"-data"))

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def stream(self, method, url):
            assert method == "GET"
            assert url == "https://media.example.test/clip.mp4"
            return Response()

    monkeypatch.setattr(remote_import, "_validate_url", lambda url: None)
    monkeypatch.setattr(remote_import.httpx, "Client", Client)

    path, filename, content_type = remote_import.download_remote_video(
        "https://media.example.test/clip.mp4", Path(tmp_path) / "project"
    )

    assert path.read_bytes() == b"video-data"
    assert filename == "clip.mp4"
    assert content_type == "video/mp4"


def test_download_remote_video_imports_hls_with_ffmpeg(monkeypatch, tmp_path):
    class Response:
        status_code = 200
        headers = {"content-type": "application/vnd.apple.mpegurl"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def close(self):
            return None

        def raise_for_status(self):
            return None

        def iter_bytes(self, _chunk_size):
            return iter((b"#EXTM3U\n#EXTINF:4,\nsegment.ts\n#EXT-X-ENDLIST\n",))

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def stream(self, method, url):
            assert method == "GET"
            assert url == "https://media.example.test/index.m3u8"
            return Response()

    imported = tmp_path / "project.mp4"
    monkeypatch.setattr(remote_import, "_validate_url", lambda url: None)
    monkeypatch.setattr(remote_import.httpx, "Client", Client)
    monkeypatch.setattr(remote_import, "_download_hls_video", lambda url, stem: (imported, "index.mp4", "video/mp4"))

    assert remote_import.download_remote_video("https://media.example.test/index.m3u8", tmp_path / "project") == (
        imported,
        "index.mp4",
        "video/mp4",
    )


def test_hls_reference_validation_checks_segments_and_nested_playlists(monkeypatch):
    checked = []
    monkeypatch.setattr(remote_import, "_validate_url", checked.append)

    references, playlists = remote_import._hls_references(
        "https://media.example.test/master.m3u8",
        "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1280000\nchild.m3u8\n#EXT-X-KEY:METHOD=AES-128,URI=key.bin\n",
    )

    assert references == {
        "https://media.example.test/child.m3u8",
        "https://media.example.test/key.bin",
    }
    assert playlists == {"https://media.example.test/child.m3u8"}
    assert checked == [
        "https://media.example.test/child.m3u8",
        "https://media.example.test/key.bin",
    ]


def test_hls_playlist_tree_rejects_live_media_playlist(monkeypatch):
    class Client:
        pass

    monkeypatch.setattr(
        remote_import,
        "_read_hls_manifest",
        lambda client, url: (url, "#EXTM3U\n#EXTINF:4,\nsegment.ts\n"),
    )
    monkeypatch.setattr(remote_import, "_validate_url", lambda url: None)

    import pytest

    with pytest.raises(remote_import.RemoteImportError, match="Live HLS streams"):
        remote_import._validate_hls_playlist_tree(Client(), "https://media.example.test/live.m3u8")


def test_hls_playlist_tree_accepts_vod_playlist_type(monkeypatch):
    class Client:
        pass

    monkeypatch.setattr(
        remote_import,
        "_read_hls_manifest",
        lambda client, url: (url, "#EXTM3U\n#EXT-X-PLAYLIST-TYPE:VOD\n#EXTINF:4,\nsegment.ts\n"),
    )
    monkeypatch.setattr(remote_import, "_validate_url", lambda url: None)

    remote_import._validate_hls_playlist_tree(Client(), "https://media.example.test/vod.m3u8")

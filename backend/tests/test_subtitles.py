import pytest

from app.subtitles import parse_srt


def test_parse_srt_normalizes_segments():
    items = parse_srt("1\n00:00:01,500 --> 00:00:03,000\n第一句\n\n2\n00:00:04,000 --> 00:00:05,250\n第二句")
    assert len(items) == 2
    assert items[0].start_seconds == 1.5
    assert items[1].end_seconds == 5.25


def test_parse_srt_requires_valid_segment():
    with pytest.raises(ValueError):
        parse_srt("这是普通文本")

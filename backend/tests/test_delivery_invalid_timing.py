from app.delivery import narration_beats


def test_delivery_timing_clamps_an_isolated_short_audio_beat_to_minimum_duration():
    timeline = {
        "clips": [{
            "order": 1,
            "start_seconds": 0,
            "end_seconds": 1,
            "narration_section": "测试",
            "narration_text": "正常旁白。",
        }]
    }
    beats = narration_beats(timeline, [{"text": "正常旁白。", "delivery_duration_seconds": 0.07}])
    assert beats[0].duration == 0.25


def test_delivery_timing_rejects_nonpositive_audio_duration():
    timeline = {
        "clips": [{
            "order": 1,
            "start_seconds": 0,
            "end_seconds": 1,
            "narration_section": "测试",
            "narration_text": "正常旁白。",
        }]
    }
    try:
        narration_beats(timeline, [{"text": "正常旁白。", "delivery_duration_seconds": 0}])
    except ValueError as exc:
        assert "invalid beat duration" in str(exc)
    else:
        raise AssertionError("zero-duration timing must remain invalid")

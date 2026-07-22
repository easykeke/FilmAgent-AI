from app.delivery import narration_beats, visual_cuts


def test_delivery_timing_uses_natural_audio_clock_and_preserves_source_range():
    timeline = {
        "clips": [{
            "order": 1,
            "start_seconds": 10,
            "end_seconds": 14,
            "narration_section": "开场",
            "narration_text": "第一句。第二句。",
        }]
    }
    timing = [
        {"text": "第一句。", "delivery_duration_seconds": 3.0},
        {"text": "第二句。", "delivery_duration_seconds": 5.0},
    ]
    beats = narration_beats(timeline, timing)
    assert [beat.duration for beat in beats] == [3.0, 5.0]
    assert beats[0].source_start == 10
    assert beats[-1].source_end == 14
    assert sum(cut.duration for cut in visual_cuts(beats, max_duration=1.5)) == 8.0


def test_delivery_timing_keeps_speech_and_pause_separate_for_subtitles():
    beats = narration_beats(
        {"clips": [{"order": 1, "start_seconds": 0, "end_seconds": 4, "narration_text": "第一句。"}]},
        [{"text": "第一句。", "speech_duration_seconds": 1.8, "pause_after_seconds": 0.42, "delivery_duration_seconds": 2.22}],
    )
    assert beats[0].duration == 2.22
    assert beats[0].subtitle_duration == 1.8
    assert beats[0].pause_after_seconds == 0.42
from app.delivery import narration_beats, visual_cuts


def test_narration_beats_split_sentences_and_preserve_total_duration():
    timeline = {
        "clips": [
            {"order": 1, "start_seconds": 10, "end_seconds": 18, "narration_section": "开场", "narration_text": "第一句制造悬念。第二句推进冲突！"},
        ]
    }
    beats = narration_beats(timeline)
    assert [item.narration_text for item in beats] == ["第一句制造悬念。", "第二句推进冲突！"]
    assert beats[0].source_start == 10
    assert beats[-1].source_end == 18
    assert sum(item.duration for item in beats) == 8


def test_visual_cuts_limit_each_shot_duration():
    timeline = {"clips": [{"order": 1, "start_seconds": 0, "end_seconds": 8, "narration_section": "开场", "narration_text": "这是一个没有标点但足够长的镜头内容"}]}
    cuts = visual_cuts(narration_beats(timeline), max_duration=3.4)
    assert len(cuts) == 3
    assert max(item.duration for item in cuts) <= 3.4

def test_narration_beats_preserve_editorial_order_when_source_times_jump():
    timeline = {"clips": [
        {"order": 1, "start_seconds": 300, "end_seconds": 304, "narration_section": "钩子", "narration_text": "先看危机。"},
        {"order": 2, "start_seconds": 180, "end_seconds": 184, "narration_section": "回溯", "narration_text": "再交代起因。"},
    ]}
    beats = narration_beats(timeline)
    assert [item.narration_text for item in beats] == ["先看危机。", "再交代起因。"]

def test_narration_beats_do_not_hard_split_a_long_unpunctuated_sentence():
    timeline = {"clips": [{"order": 1, "start_seconds": 0, "end_seconds": 8, "narration_text": "这是完整的一句话即使它超过二十八个字也应保持为同一条字幕和旁白单元"}]}
    beats = narration_beats(timeline)
    assert [beat.narration_text for beat in beats] == ["这是完整的一句话即使它超过二十八个字也应保持为同一条字幕和旁白单元"]
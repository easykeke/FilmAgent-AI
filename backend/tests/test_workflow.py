from app.workflow import _normalise_script_result


def test_normalise_script_result_accepts_list_payload():
    result = {"_list": [{"section": "钩子", "narration": "他以为只是一次团建。", "source_times": ["120.0-126.0"]}]}
    script = _normalise_script_result(result, "电影解说", 75)
    assert script["title"] == "电影解说"
    assert script["paragraphs"][0]["source_times"] == [120.0]
    assert script["paragraphs"][0]["estimated_seconds"] >= 3

def test_shortform_package_falls_back_to_source_times_when_matches_missing():
    from app.workflow import _shortform_package

    class Client:
        configured = True
        def complete_json(self, system, user, schema):
            return {"title": "短片", "paragraphs": [{"section": "钩子", "estimated_seconds": 5, "narration": "他刚上车，就发现所有人都在撒谎。", "source_times": [12]}]}

    package = _shortform_package("短片", [], Client(), 75)
    assert package["clip_matches"][0]["start_seconds"] == 12

def test_shortform_package_prefers_source_time_to_editorial_output_time():
    from app.workflow import _shortform_package

    class Client:
        configured = True
        def complete_json(self, system, user, schema):
            return {"paragraphs": [{"section": "钩子", "estimated_seconds": 4, "narration": "门一关，所有人都开始后悔。", "source_times": [300]}], "clip_matches": [{"narration_section": "钩子", "start_seconds": 0, "end_seconds": 4}]}

    package = _shortform_package("短片", [], Client(), 75)
    assert package["clip_matches"][0]["start_seconds"] == 300
    assert package["clip_matches"][0]["end_seconds"] == 304

def test_longform_package_generates_chapters_with_source_alignment():
    from app.schemas import SubtitleSegment
    from app.workflow import _longform_package

    class Client:
        configured = True
        calls = 0
        def complete_json(self, system, user, schema):
            self.calls += 1
            return {"summary": "章节摘要", "paragraphs": [{"section": "推进", "estimated_seconds": 15, "narration": "故事继续推进。", "source_times": [self.calls * 100]}] * 7}

    segments = [SubtitleSegment(index=i, start_seconds=i * 10, end_seconds=i * 10 + 5, text=f"字幕{i}") for i in range(1, 13)]
    client = Client()
    package = _longform_package("长片", segments, client, 720)
    assert client.calls == 6
    assert len(package["narration_script"]["paragraphs"]) == 42
    assert sum(item["estimated_seconds"] for item in package["narration_script"]["paragraphs"]) == 720
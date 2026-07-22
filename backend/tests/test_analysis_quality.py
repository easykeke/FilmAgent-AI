from app.analysis_quality import analysis_gaps, generate_story_analysis
from app.schemas import SubtitleSegment


def _segments():
    return [SubtitleSegment(index=index, start_seconds=index * 10, end_seconds=index * 10 + 5, text=f"\u5b57\u5e55{index}") for index in range(6)]


def _structure():
    return [
        {"phase": "\u80cc\u666f\u4ea4\u4ee3", "range": "0-10", "purpose": "\u5efa\u7acb\u80cc\u666f", "evidence": "\u5b57\u5e550"},
        {"phase": "\u4e8b\u4ef6\u8fdb\u5c55", "range": "10-20", "purpose": "\u63a8\u8fdb\u60c5\u8282", "evidence": "\u5b57\u5e551"},
        {"phase": "\u77db\u76fe\u51fa\u73b0", "range": "20-30", "purpose": "\u5f62\u6210\u51b2\u7a81", "evidence": "\u5b57\u5e552"},
        {"phase": "\u5371\u673a\u5347\u7ea7", "range": "30-40", "purpose": "\u63a8\u9ad8\u7d27\u5f20\u5ea6", "evidence": "\u5b57\u5e553"},
        {"phase": "\u7ed3\u5c40\u6536\u675f", "range": "40-\u7ed3\u675f", "purpose": "\u5b8c\u6210\u6536\u675f", "evidence": "\u5b57\u5e555"},
    ]


def _complete_analysis():
    return {
        "summary": "\u5b8c\u6574\u5206\u6790\u3002",
        "characters": [{"name": "\u7532", "role": "\u4e3b\u8981\u4eba\u7269", "relationship": "\u4e0e\u4e59\u5b58\u5728\u51b2\u7a81"}],
        "story_structure": _structure(),
        "story_points": [{"time": index * 10, "type": "\u5267\u60c5\u8282\u70b9", "description": f"\u4e8b\u4ef6{index}", "importance": "medium"} for index in range(6)],
    }


def test_analysis_gaps_detects_empty_editorial_sections():
    assert analysis_gaps({"summary": "\u4ec5\u6709\u6458\u8981", "characters": [], "story_structure": [], "story_points": []}) == ["characters", "story_structure", "story_points"]


def test_analysis_repair_calls_only_analysis_and_preserves_existing_summary():
    class Client:
        configured = True
        calls = 0

        def complete_json(self, system, user, schema):
            self.calls += 1
            return _complete_analysis()

    client = Client()
    repaired = generate_story_analysis("\u6807\u9898", _segments(), client, False, {"summary": "\u4fdd\u7559\u6458\u8981", "characters": [], "story_structure": [], "story_points": []})
    assert client.calls == 1
    assert repaired["summary"] == "\u5b8c\u6574\u5206\u6790\u3002"
    assert not analysis_gaps(repaired)


def test_legacy_three_act_structure_requires_dynamic_repair():
    analysis = _complete_analysis()
    analysis["three_act_structure"] = [
        {"act": "\u7b2c\u4e00\u5e55", "range": "0-10", "purpose": "\u8bbe\u5b9a", "evidence": "\u5b57\u5e550"},
        {"act": "\u7b2c\u4e8c\u5e55", "range": "10-30", "purpose": "\u51b2\u7a81", "evidence": "\u5b57\u5e552"},
        {"act": "\u7b2c\u4e09\u5e55", "range": "30-\u7ed3\u675f", "purpose": "\u6536\u675f", "evidence": "\u5b57\u5e555"},
    ]
    del analysis["story_structure"]
    assert analysis_gaps(analysis) == ["story_structure"]


def test_story_structure_requires_three_to_eight_phases():
    analysis = _complete_analysis()
    analysis["story_structure"] = _structure()[:2]
    assert analysis_gaps(analysis) == ["story_structure"]
    analysis["story_structure"] = _structure() + _structure()[:4]
    assert analysis_gaps(analysis) == ["story_structure"]


def test_visible_english_requires_chinese_regeneration():
    analysis = _complete_analysis()
    analysis["characters"][0]["role"] = "leader"
    analysis["story_structure"][0]["phase"] = "Opening"
    analysis["story_points"][0]["description"] = "opening event"
    assert analysis_gaps(analysis) == ["characters", "story_structure", "story_points"]


def test_complete_analysis_avoids_another_model_request():
    class Client:
        configured = True

        def complete_json(self, *args):
            raise AssertionError("\u5b8c\u6574\u5206\u6790\u4e0d\u5e94\u91cd\u65b0\u751f\u6210")

    assert generate_story_analysis("\u6807\u9898", _segments(), Client(), False, _complete_analysis())["characters"][0]["name"] == "\u7532"


def test_analysis_retries_only_the_missing_field():
    class Client:
        configured = True
        requests = []

        def complete_json(self, system, user, schema):
            self.requests.append(user)
            if len(self.requests) == 1:
                return {"summary": "剧情摘要"}
            if len(self.requests) == 2:
                return {"characters": _complete_analysis()["characters"]}
            if len(self.requests) == 3:
                return {"story_structure": _structure()}
            return {"story_points": _complete_analysis()["story_points"]}

    repaired = generate_story_analysis("\u6807\u9898", _segments(), Client(), False)
    assert not analysis_gaps(repaired)
    assert len(repaired["story_structure"]) == 5

def test_story_points_fall_back_to_traceable_chinese_timeline_markers():
    class Client:
        configured = True

        def complete_json(self, _system, _user, _schema):
            return {"story_points": [{"time": 0, "type": "plot", "description": "opening", "importance": "medium"}]}

    existing = _complete_analysis()
    existing["story_points"] = []
    repaired = generate_story_analysis("\u6807\u9898", _segments(), Client(), False, existing)
    assert len(repaired["story_points"]) >= 6
    assert all(point["type"] == "\u5b57\u5e55\u65f6\u95f4\u8282\u70b9" for point in repaired["story_points"])
    assert all("\u4eba\u5de5\u6838\u9a8c" in point["description"] for point in repaired["story_points"])
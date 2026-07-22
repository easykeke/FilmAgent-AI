from app.schemas import SubtitleSegment
from app.workflow import run_workflow


def _analysis_response():
    return {
        "summary": "\u5b8c\u6574\u5206\u6790",
        "characters": [{"name": "\u4eba\u7269", "role": "\u4e3b\u8981\u4eba\u7269", "relationship": "\u4e0e\u56e2\u961f\u5b58\u5728\u51b2\u7a81"}],
        "story_structure": [
            {"phase": "\u80cc\u666f\u4ea4\u4ee3", "range": "0-1", "purpose": "\u5efa\u7acb\u80cc\u666f", "evidence": "\u5b57\u5e551"},
            {"phase": "\u4e8b\u4ef6\u63a8\u8fdb", "range": "1-2", "purpose": "\u4ea4\u4ee3\u65b0\u4e8b\u4ef6", "evidence": "\u5b57\u5e552"},
            {"phase": "\u77db\u76fe\u5347\u7ea7", "range": "2-3", "purpose": "\u63a8\u9ad8\u51b2\u7a81", "evidence": "\u5b57\u5e553"},
        ],
        "story_points": [
            {"time": index * 10, "type": "\u8282\u70b9", "description": f"\u4e8b\u4ef6{index}", "importance": "medium"}
            for index in range(6)
        ],
    }


def test_run_workflow_validates_analysis_before_generating_chapters():
    class Client:
        configured = True
        calls = 0

        def complete_json(self, system, user, schema):
            self.calls += 1
            if self.calls == 1:
                return _analysis_response()
            return {
                "summary": "chapter summary",
                "paragraphs": [{"section": "progress", "estimated_seconds": 15, "narration": "The story continues.", "source_times": [self.calls * 100]}] * 7,
            }

    segments = [SubtitleSegment(index=index, start_seconds=index * 10, end_seconds=index * 10 + 5, text=f"subtitle {index}") for index in range(1, 13)]
    client = Client()
    package = run_workflow("long video", segments, client, False, 720)
    script = package["narration_script"]
    assert client.calls == 7
    assert sum(item["estimated_seconds"] for item in script["paragraphs"]) < 720
    assert package["commentary_plan"]["timing_assessment"]["status"] == "too_sparse"


def test_invalid_analysis_stops_before_chapter_generation():
    class Client:
        configured = True
        calls = 0

        def complete_json(self, system, user, schema):
            self.calls += 1
            return {"characters": [{"name": "A", "role": "\u4e3b\u8981\u4eba\u7269", "relationship": "unknown"}]}

    segments = [SubtitleSegment(index=index, start_seconds=index * 10, end_seconds=index * 10 + 5, text=f"subtitle {index}") for index in range(1, 13)]
    try:
        run_workflow("long video", segments, Client(), False, 720)
    except RuntimeError as exc:
        assert "story_structure" in str(exc)
    else:
        raise AssertionError("incomplete analysis must stop the workflow")
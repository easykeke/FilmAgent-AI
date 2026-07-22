from app.rendering_anchors import _source_subtitle_mask_filter


def test_source_subtitle_mask_blurs_lower_source_region():
    value = _source_subtitle_mask_filter(720, 1280)
    assert "crop=720:282:0:998" in value
    assert "boxblur" in value
    assert "overlay=0:998" in value
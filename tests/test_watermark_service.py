from src.watermark_service import PublishImage, choose_watermark


def test_blank_creator_label_gets_a_visible_default_before_publish():
    image = PublishImage("aW1hZ2U=", "creator.png", "  ", "releases/creator.png")

    assert choose_watermark(image) == "developer-tools preview"


def test_creator_label_is_preserved_for_the_watermark_request():
    image = PublishImage("aW1hZ2U=", "creator.png", " Solo Studio ", "releases/creator.png")

    assert choose_watermark(image) == "Solo Studio"

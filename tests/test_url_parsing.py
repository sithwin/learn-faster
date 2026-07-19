import pytest

from learn import extract_video_id

VALID_ID = "dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "url",
    [
        f"https://www.youtube.com/watch?v={VALID_ID}",
        f"https://youtube.com/watch?v={VALID_ID}",
        f"https://m.youtube.com/watch?v={VALID_ID}",
        f"https://www.youtube.com/watch?v={VALID_ID}&t=42s&list=PL123",
        f"https://youtu.be/{VALID_ID}",
        f"https://youtu.be/{VALID_ID}?t=42",
        f"https://www.youtube.com/shorts/{VALID_ID}",
        f"  https://www.youtube.com/watch?v={VALID_ID}  ",
    ],
)
def test_extracts_id_from_supported_urls(url):
    assert extract_video_id(url) == VALID_ID


@pytest.mark.parametrize(
    "url",
    [
        "https://vimeo.com/12345",
        "https://www.youtube.com/watch",
        "https://www.youtube.com/watch?v=too-short",
        "not a url at all",
        "https://www.youtube.com/shorts/",
        "",
    ],
)
def test_rejects_invalid_urls(url):
    with pytest.raises(ValueError):
        extract_video_id(url)

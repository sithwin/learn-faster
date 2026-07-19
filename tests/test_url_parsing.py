import pytest

from learn import extract_video_id, sanitize_filename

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


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Build a REST API in Python", "Build a REST API in Python"),
        ('FastAPI: from "zero" to <hero>?', "FastAPI from zero to hero"),
        ("a/b\\c|d*e", "abcde"),
        ("  spaced   out  ", "spaced out"),
        ("ends with dots...", "ends with dots"),
        ("///???***", "untitled"),
        ("x" * 200, "x" * 120),
    ],
)
def test_sanitize_filename(title, expected):
    assert sanitize_filename(title) == expected


def test_fetch_title_falls_back_to_video_id_on_failure(monkeypatch):
    import urllib.request

    from learn import fetch_title

    def boom(*args, **kwargs):
        raise OSError("network down")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    assert fetch_title("dQw4w9WgXcQ") == "dQw4w9WgXcQ"


def test_load_env_reads_key_and_ignores_comments(tmp_path, monkeypatch):
    from learn import load_env

    env_file = tmp_path / ".env"
    env_file.write_text(
        "# my secrets\n"
        "\n"
        'GEMINI_API_KEY = "abc123"\n'
        "malformed line without equals\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    load_env(env_file)
    import os

    assert os.environ["GEMINI_API_KEY"] == "abc123"


def test_load_env_never_overrides_existing_env(tmp_path, monkeypatch):
    from learn import load_env

    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=from-file\n", encoding="utf-8")
    monkeypatch.setenv("GEMINI_API_KEY", "from-shell")
    load_env(env_file)
    import os

    assert os.environ["GEMINI_API_KEY"] == "from-shell"


def test_load_env_missing_file_is_noop(tmp_path):
    from learn import load_env

    load_env(tmp_path / "does-not-exist.env")


def test_build_prompt_tolerates_braces():
    from learn import build_prompt

    result = build_prompt("My {title}", 'code: dict = {"key": value}')
    assert 'dict = {"key": value}' in result
    assert "My {title}" in result

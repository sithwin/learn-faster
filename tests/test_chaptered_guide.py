import urllib.error
import urllib.request

from learn import (
    CHAPTER_THRESHOLD_WORDS,
    TranscriptSegment,
    flatten_transcript,
    format_timestamp,
    is_long_transcript,
    render_timestamped,
    slice_transcript,
)


def _segments():
    return [
        TranscriptSegment(0.0, "Welcome to the course."),
        TranscriptSegment(5.0, "Today we cover Python basics."),
        TranscriptSegment(12.0, "Let's start with variables."),
        TranscriptSegment(20.0, "Now let's look at functions."),
    ]


def test_flatten_transcript_joins_all_text_with_spaces():
    assert flatten_transcript(_segments()) == (
        "Welcome to the course. Today we cover Python basics. "
        "Let's start with variables. Now let's look at functions."
    )


def test_flatten_transcript_empty_list_is_empty_string():
    assert flatten_transcript([]) == ""


def test_slice_transcript_returns_segments_in_range():
    assert slice_transcript(_segments(), 5.0, 20.0) == (
        "Today we cover Python basics. Let's start with variables."
    )


def test_slice_transcript_end_none_runs_to_end():
    assert slice_transcript(_segments(), 12.0, None) == (
        "Let's start with variables. Now let's look at functions."
    )


def test_slice_transcript_boundary_mid_segment_uses_segment_start_only():
    # A chapter boundary at t=10 falls inside the segment starting at t=5
    # (which keeps playing until the next segment at t=12). Since matching
    # is by segment start time only, that segment stays with the earlier
    # slice — it is never split mid-text.
    assert slice_transcript(_segments(), 0.0, 10.0) == (
        "Welcome to the course. Today we cover Python basics."
    )
    assert slice_transcript(_segments(), 10.0, None) == (
        "Let's start with variables. Now let's look at functions."
    )


def test_slice_transcript_single_segment():
    single = [TranscriptSegment(0.0, "Just one line.")]
    assert slice_transcript(single, 0.0, None) == "Just one line."


def test_format_timestamp_under_a_minute():
    assert format_timestamp(0) == "0:00:00"


def test_format_timestamp_minutes_and_seconds():
    assert format_timestamp(65) == "0:01:05"


def test_format_timestamp_over_an_hour():
    assert format_timestamp(3661) == "1:01:01"


def test_format_timestamp_multiple_hours():
    assert format_timestamp(7325) == "2:02:05"


def test_render_timestamped_produces_one_line_per_segment():
    segments = [
        TranscriptSegment(0.0, "Hello"),
        TranscriptSegment(65.0, "World"),
    ]
    assert render_timestamped(segments) == "[0:00:00] Hello\n[0:01:05] World"


def test_is_long_transcript_below_threshold():
    short = [TranscriptSegment(0.0, "word " * 100)]
    assert is_long_transcript(short) is False


def test_is_long_transcript_at_or_above_threshold():
    long_ = [TranscriptSegment(0.0, "word " * CHAPTER_THRESHOLD_WORDS)]
    assert is_long_transcript(long_) is True


from learn import Chapter, assemble_guide, build_table_of_contents, parse_chapters_json


def test_parse_chapters_json_valid_array():
    text = (
        '[{"start_seconds": 0, "title": "Intro"}, '
        '{"start_seconds": 120, "title": "Deep Dive"}]'
    )
    assert parse_chapters_json(text) == [
        Chapter(0.0, "Intro"),
        Chapter(120.0, "Deep Dive"),
    ]


def test_parse_chapters_json_strips_code_fence():
    text = (
        "```json\n"
        '[{"start_seconds": 5, "title": "Setup"}]\n'
        "```"
    )
    assert parse_chapters_json(text) == [Chapter(0.0, "Setup")]


def test_parse_chapters_json_forces_first_chapter_to_start_at_zero():
    text = '[{"start_seconds": 42, "title": "Late Start"}]'
    assert parse_chapters_json(text) == [Chapter(0.0, "Late Start")]


def test_parse_chapters_json_sorts_by_start():
    text = (
        '[{"start_seconds": 200, "title": "Second"}, '
        '{"start_seconds": 10, "title": "First"}]'
    )
    result = parse_chapters_json(text)
    assert [c.title for c in result] == ["First", "Second"]
    assert result[0].start == 0.0  # first chapter forced to 0.0


def test_parse_chapters_json_skips_invalid_items():
    text = (
        '[{"start_seconds": 0, "title": "Good"}, '
        '{"title": "Missing start"}, '
        '{"start_seconds": -5, "title": "Negative"}, '
        '{"start_seconds": 10}]'
    )
    result = parse_chapters_json(text)
    assert result == [Chapter(0.0, "Good")]


def test_parse_chapters_json_malformed_returns_none():
    assert parse_chapters_json("not json at all") is None


def test_parse_chapters_json_not_a_list_returns_none():
    assert parse_chapters_json('{"start_seconds": 0, "title": "x"}') is None


def test_parse_chapters_json_empty_list_returns_none():
    assert parse_chapters_json("[]") is None


def test_build_table_of_contents_links_to_slugified_anchors():
    chapters = [Chapter(0.0, "Intro"), Chapter(120.0, "Deep Dive: Part 2!")]
    toc = build_table_of_contents(chapters)
    assert "- [Chapter 1: Intro](#chapter-1-intro)" in toc
    assert "- [Chapter 2: Deep Dive: Part 2!](#chapter-2-deep-dive-part-2)" in toc


def test_assemble_guide_joins_overview_toc_and_sections_in_order():
    result = assemble_guide(
        overview="# My Video\n\nOverview text.",
        toc="## Table of Contents\n- [Chapter 1: A](#chapter-1-a)",
        sections=["### Chapter 1: A\n\nContent A.", "### Chapter 2: B\n\nContent B."],
    )
    assert result.index("Overview text.") < result.index("Table of Contents")
    assert result.index("Table of Contents") < result.index("Content A.")
    assert result.index("Content A.") < result.index("Content B.")


import pytest

from learn import (
    Chapter,
    ChapterDetectionFailed,
    TranscriptSegment,
    detect_chapters,
    generate_chapter_section,
    generate_overview,
    generate_training_guide,
)


class _FakeResponse:
    def __init__(self, text):
        self.text = text


class _FakeModels:
    def __init__(self, responses):
        self._responses = list(responses)

    def generate_content(self, model, contents):
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return _FakeResponse(item)


class _FakeClient:
    def __init__(self, responses):
        self.models = _FakeModels(responses)


def _training_segments():
    return [
        TranscriptSegment(0.0, "Welcome. "),
        TranscriptSegment(100.0, "Now the deep dive. "),
    ]


def test_detect_chapters_raises_on_client_error(monkeypatch):
    def _urlopen(request, timeout=None):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    client = _FakeClient([RuntimeError("boom")])
    with pytest.raises(ChapterDetectionFailed):
        detect_chapters(client, "Title", _training_segments())


def test_detect_chapters_raises_on_malformed_json():
    client = _FakeClient(["not json"])
    with pytest.raises(ChapterDetectionFailed):
        detect_chapters(client, "Title", _training_segments())


def test_detect_chapters_returns_parsed_chapters():
    client = _FakeClient(['[{"start_seconds": 0, "title": "Intro"}]'])
    result = detect_chapters(client, "Title", _training_segments())
    assert result == [Chapter(0.0, "Intro")]


def test_generate_overview_succeeds_first_try():
    client = _FakeClient(["# Title\n\nOverview."])
    assert generate_overview(client, "Title", "transcript") == "# Title\n\nOverview."


def test_generate_overview_retries_once_then_succeeds(monkeypatch):
    monkeypatch.setattr("learn.time.sleep", lambda _seconds: None)
    client = _FakeClient([RuntimeError("boom"), "# Title\n\nRecovered."])
    assert generate_overview(client, "Title", "transcript") == "# Title\n\nRecovered."


def test_generate_overview_placeholder_after_two_failures(monkeypatch):
    monkeypatch.setattr("learn.time.sleep", lambda _seconds: None)

    def _urlopen(request, timeout=None):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    client = _FakeClient([RuntimeError("boom"), RuntimeError("boom again")])
    result = generate_overview(client, "My Video", "transcript")
    assert "# My Video" in result
    assert "Could not generate an overview" in result
    assert "ollama serve" in result


def test_generate_chapter_section_succeeds_first_try():
    client = _FakeClient(["### Chapter 1: Intro\n\nContent."])
    result = generate_chapter_section(client, "Title", 1, "Intro", "transcript")
    assert result == "### Chapter 1: Intro\n\nContent."


def test_generate_chapter_section_retries_twice_then_succeeds(monkeypatch):
    monkeypatch.setattr("learn.time.sleep", lambda _seconds: None)
    client = _FakeClient([RuntimeError("a"), RuntimeError("b"), "### Chapter 1: Intro\n\nOK."])
    result = generate_chapter_section(client, "Title", 1, "Intro", "transcript")
    assert result == "### Chapter 1: Intro\n\nOK."


def test_generate_chapter_section_placeholder_after_three_failures(monkeypatch):
    monkeypatch.setattr("learn.time.sleep", lambda _seconds: None)

    def _urlopen(request, timeout=None):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    client = _FakeClient([RuntimeError("x"), RuntimeError("y"), RuntimeError("network down")])
    result = generate_chapter_section(client, "Title", 2, "Deep Dive", "transcript")
    assert result == (
        "### Chapter 2: Deep Dive\n\n"
        "*Could not generate this section (Gemini error: network down) "
        "and Ollama isn't running — start it with `ollama serve`. "
        "Re-run the tool to retry.*"
    )


def test_generate_training_guide_assembles_full_pipeline(monkeypatch):
    monkeypatch.setattr("learn.time.sleep", lambda _seconds: None)
    client = _FakeClient(
        [
            '[{"start_seconds": 0, "title": "Intro"}, {"start_seconds": 100, "title": "Deep Dive"}]',
            "# My Video\n\n## What you'll learn\n\nStuff.",
            "### Chapter 1: Intro\n\nWelcome content.",
            "### Chapter 2: Deep Dive\n\nDeep content.",
        ]
    )
    result = generate_training_guide(client, _training_segments(), "My Video")
    assert result.index("What you'll learn") < result.index("Table of Contents")
    assert result.index("Table of Contents") < result.index("Welcome content.")
    assert result.index("Welcome content.") < result.index("Deep content.")


def test_generate_training_guide_raises_when_detection_fails(monkeypatch):
    def _urlopen(request, timeout=None):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    client = _FakeClient([RuntimeError("boom")])
    with pytest.raises(ChapterDetectionFailed):
        generate_training_guide(client, _training_segments(), "My Video")


def test_detect_chapters_falls_back_to_ollama_on_gemini_failure(monkeypatch):
    def _urlopen(request, timeout=None):
        import json as _json

        class _Resp:
            def read(self_inner):
                return _json.dumps(
                    {"response": '[{"start_seconds": 0, "title": "Intro"}]'}
                ).encode("utf-8")

            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *exc):
                return False

        return _Resp()

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    client = _FakeClient([RuntimeError("boom")])
    result = detect_chapters(client, "Title", _training_segments())
    assert result == [Chapter(0.0, "Intro")]


def test_detect_chapters_falls_back_to_ollama_on_empty_gemini_response(monkeypatch):
    def _urlopen(request, timeout=None):
        import json as _json

        class _Resp:
            def read(self_inner):
                return _json.dumps(
                    {"response": '[{"start_seconds": 0, "title": "Intro"}]'}
                ).encode("utf-8")

            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *exc):
                return False

        return _Resp()

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    client = _FakeClient([""])
    result = detect_chapters(client, "Title", _training_segments())
    assert result == [Chapter(0.0, "Intro")]


def test_detect_chapters_raises_combined_error_when_both_fail(monkeypatch):
    def _urlopen(request, timeout=None):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    client = _FakeClient([RuntimeError("boom")])
    with pytest.raises(ChapterDetectionFailed) as excinfo:
        detect_chapters(client, "Title", _training_segments())
    assert "boom" in str(excinfo.value)
    assert "ollama serve" in str(excinfo.value)


def test_generate_overview_falls_back_to_ollama_after_retries_exhausted(monkeypatch):
    monkeypatch.setattr("learn.time.sleep", lambda _seconds: None)

    def _urlopen(request, timeout=None):
        import json as _json

        class _Resp:
            def read(self_inner):
                return _json.dumps({"response": "# Local Overview"}).encode("utf-8")

            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *exc):
                return False

        return _Resp()

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    client = _FakeClient([RuntimeError("boom"), RuntimeError("boom again")])
    result = generate_overview(client, "My Video", "transcript")
    assert result == "# Local Overview"


def test_generate_chapter_section_falls_back_to_ollama_after_retries_exhausted(monkeypatch):
    monkeypatch.setattr("learn.time.sleep", lambda _seconds: None)

    def _urlopen(request, timeout=None):
        import json as _json

        class _Resp:
            def read(self_inner):
                return _json.dumps(
                    {"response": "### Chapter 1: Intro\n\nLocal content."}
                ).encode("utf-8")

            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *exc):
                return False

        return _Resp()

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    client = _FakeClient([RuntimeError("a"), RuntimeError("b"), RuntimeError("c")])
    result = generate_chapter_section(client, "Title", 1, "Intro", "transcript")
    assert result == "### Chapter 1: Intro\n\nLocal content."

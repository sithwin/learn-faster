# Chaptered Training Guide Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an automatic chaptered pipeline to `learn.py` for long videos (multi-hour training sessions), producing one structured guide with a table of contents and per-chapter sections, while short videos keep today's existing flat single-call guide unchanged.

**Architecture:** After transcript fetch, a word-count check picks the pipeline. Long transcripts go through three Gemini phases — chapter detection (one call), overview (one call, retried once), per-chapter generation (one call per chapter, retried twice) — assembled into one markdown file. Any transcript below the threshold, or any chapter-detection failure, falls back to today's existing single-call `generate_guide`.

**Tech Stack:** Python 3.9+, `google-genai` (already a dependency), `pytest`. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-07-21-chaptered-training-guide-design.md`

## Global Constraints

- Single video only — no playlist support (spec's stated scope).
- Chapter threshold: transcript word count ≥ 3,000 routes to the chaptered pipeline; below that, today's flat `generate_guide` path is used unchanged.
- Chapter detection targets 5-15 chapters for a multi-hour video (major sections, not one per subtopic).
- Chapter-detection call fails, or its response is not valid/parseable JSON → the whole run falls back to the flat single-call guide. No retry for this call.
- Overview call fails → retried once; if still failing, a minimal placeholder header (title only, no prerequisites) is used and processing continues.
- A per-chapter call fails → retried twice (3 attempts total) with backoff; if still failing, that chapter's section becomes exactly:
  ```
  ### Chapter N: <title>
  *Could not generate this section (Gemini error: <short reason>). Re-run the tool to retry.*
  ```
  and the pipeline continues to the next chapter.
- Small fixed delay (1-2s) between per-chapter Gemini calls to reduce free-tier rate-limit errors.
- Final guide has no timestamps or video references (same rule as today's `GUIDE_PROMPT`).
- Output location unchanged: `guides/<sanitized-title>.md`.
- Model exactly `gemini-flash-latest` (matches current `learn.py`); key from `GEMINI_API_KEY`.
- No new prompt-building via `str.format` — use the existing `.replace()`-based brace-safety pattern (`build_prompt`) for all new prompts too.

---

### Task 1: Transcript segment helpers

**Files:**
- Modify: `learn.py` (add after the `fetch_transcript` function, ~line 91)
- Create: `tests/test_chaptered_guide.py`

**Interfaces:**
- Produces: `TranscriptSegment` (NamedTuple: `start: float`, `text: str`); `flatten_transcript(segments: list[TranscriptSegment]) -> str`; `slice_transcript(segments: list[TranscriptSegment], start: float, end: "float | None" = None) -> str`.

- [ ] **Step 1: Write the failing tests**

`tests/test_chaptered_guide.py`:

```python
from learn import TranscriptSegment, flatten_transcript, slice_transcript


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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_chaptered_guide.py -v`
Expected: FAIL with `ImportError: cannot import name 'TranscriptSegment' from 'learn'`.

- [ ] **Step 3: Implement in `learn.py`**

Add near the top of the file, with the other imports:

```python
from typing import NamedTuple
```

Add directly after the `fetch_transcript` function (after its closing `return " ".join(...)` line, ~line 91):

```python
class TranscriptSegment(NamedTuple):
    start: float
    text: str


def flatten_transcript(segments: "list[TranscriptSegment]") -> str:
    """Join segment text into one plain string, discarding timestamps."""
    return " ".join(seg.text for seg in segments)


def slice_transcript(
    segments: "list[TranscriptSegment]", start: float, end: "float | None" = None
) -> str:
    """Flatten only the segments whose start time falls in [start, end).

    end=None means "to the end of the transcript". A boundary that falls
    inside a segment's spoken duration is never split — matching is by
    segment start time only, so that segment stays with whichever side
    its start time belongs to.
    """
    selected = [
        seg for seg in segments if seg.start >= start and (end is None or seg.start < end)
    ]
    return flatten_transcript(selected)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_chaptered_guide.py -v`
Expected: all 6 tests PASS.

- [ ] **Step 5: Run the full suite to confirm no regressions**

Run: `python -m pytest -v`
Expected: 32 passed (26 existing + 6 new).

- [ ] **Step 6: Commit**

```bash
git add learn.py tests/test_chaptered_guide.py
git commit -m "feat: add transcript segment flatten/slice helpers"
```

---

### Task 2: Timestamp formatting and length threshold

**Files:**
- Modify: `learn.py` (add after the code from Task 1)
- Modify: `tests/test_chaptered_guide.py`

**Interfaces:**
- Consumes: `TranscriptSegment`, `flatten_transcript` (Task 1).
- Produces: `format_timestamp(seconds: float) -> str`; `render_timestamped(segments: list[TranscriptSegment]) -> str`; `CHAPTER_THRESHOLD_WORDS = 3000`; `is_long_transcript(segments: list[TranscriptSegment]) -> bool`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_chaptered_guide.py`:

```python
from learn import (
    CHAPTER_THRESHOLD_WORDS,
    format_timestamp,
    is_long_transcript,
    render_timestamped,
)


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
```

Add the missing import at the top of the test file:

```python
from learn import TranscriptSegment, flatten_transcript, slice_transcript
```

(already present from Task 1 — just confirm `TranscriptSegment` is imported since the new tests use it too).

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_chaptered_guide.py -v`
Expected: the 7 new tests FAIL with `ImportError: cannot import name 'format_timestamp' from 'learn'`.

- [ ] **Step 3: Implement in `learn.py`**

Add directly after `slice_transcript` (from Task 1):

```python
def format_timestamp(seconds: float) -> str:
    """Format seconds as H:MM:SS (no leading zero on hours)."""
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}"


def render_timestamped(segments: "list[TranscriptSegment]") -> str:
    """Render segments as one '[H:MM:SS] text' line each, for chapter detection."""
    return "\n".join(f"[{format_timestamp(seg.start)}] {seg.text}" for seg in segments)


CHAPTER_THRESHOLD_WORDS = 3000


def is_long_transcript(segments: "list[TranscriptSegment]") -> bool:
    """True when the transcript is long enough to warrant the chaptered pipeline."""
    return len(flatten_transcript(segments).split()) >= CHAPTER_THRESHOLD_WORDS
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_chaptered_guide.py -v`
Expected: all 13 tests in the file PASS.

- [ ] **Step 5: Run the full suite to confirm no regressions**

Run: `python -m pytest -v`
Expected: 39 passed (32 from Task 1 + 7 new).

- [ ] **Step 6: Commit**

```bash
git add learn.py tests/test_chaptered_guide.py
git commit -m "feat: add timestamp formatting and long-transcript threshold check"
```

---

### Task 3: Chapter parsing, table of contents, and assembly

**Files:**
- Modify: `learn.py` (add after the code from Task 2)
- Modify: `tests/test_chaptered_guide.py`

**Interfaces:**
- Consumes: nothing from Tasks 1-2 directly (pure JSON/text logic), but shares the file.
- Produces: `Chapter` (NamedTuple: `start: float`, `title: str`); `parse_chapters_json(text: str) -> "list[Chapter] | None"`; `build_table_of_contents(chapters: list[Chapter]) -> str`; `assemble_guide(overview: str, toc: str, sections: list[str]) -> str`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_chaptered_guide.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_chaptered_guide.py -v`
Expected: the 11 new tests FAIL with `ImportError: cannot import name 'Chapter' from 'learn'`.

- [ ] **Step 3: Implement in `learn.py`**

Add `import json` and `import re` to the top of the file if not already present (`re` is already imported; add `json` alongside the existing `import json` — it's already imported at line 3, so only confirm it's there).

Add directly after `is_long_transcript` (from Task 2):

```python
class Chapter(NamedTuple):
    start: float
    title: str


def _strip_code_fence(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines)
    return text.strip()


def parse_chapters_json(text: str) -> "list[Chapter] | None":
    """Parse Gemini's chapter-detection response into a validated Chapter list.

    Returns None on any malformed, non-list, or empty-after-validation
    response, signaling the caller to fall back to the flat single-call guide.
    """
    try:
        data = json.loads(_strip_code_fence(text))
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, list):
        return None

    chapters = []
    for item in data:
        if not isinstance(item, dict):
            continue
        title = item.get("title")
        start = item.get("start_seconds")
        if not isinstance(title, str) or not title.strip():
            continue
        if not isinstance(start, (int, float)) or start < 0:
            continue
        chapters.append(Chapter(start=float(start), title=title.strip()))

    if not chapters:
        return None

    chapters.sort(key=lambda c: c.start)
    chapters[0] = Chapter(start=0.0, title=chapters[0].title)
    return chapters


def _slugify_heading(text: str) -> str:
    slug = re.sub(r"[^\w\s-]", "", text.lower())
    return re.sub(r"\s+", "-", slug.strip())


def build_table_of_contents(chapters: "list[Chapter]") -> str:
    """Build a markdown TOC linking to each chapter's heading anchor."""
    lines = ["## Table of Contents"]
    for i, chapter in enumerate(chapters, start=1):
        heading = f"Chapter {i}: {chapter.title}"
        anchor = _slugify_heading(heading)
        lines.append(f"- [{heading}](#{anchor})")
    return "\n".join(lines)


def assemble_guide(overview: str, toc: str, sections: "list[str]") -> str:
    """Join the overview, table of contents, and chapter sections into one guide."""
    parts = [overview.rstrip(), toc.rstrip(), *(s.rstrip() for s in sections)]
    return "\n\n---\n\n".join(parts) + "\n"
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_chaptered_guide.py -v`
Expected: all 23 tests in the file PASS.

- [ ] **Step 5: Run the full suite to confirm no regressions**

Run: `python -m pytest -v`
Expected: 49 passed (39 from Task 2 + 10 new).

- [ ] **Step 6: Commit**

```bash
git add learn.py tests/test_chaptered_guide.py
git commit -m "feat: add chapter JSON parsing, table of contents, and guide assembly"
```

---

### Task 4: Gemini-calling functions — chapter detection, overview, per-chapter generation

**Files:**
- Modify: `learn.py` (add after the code from Task 3, and add `import time` to the top imports)
- Modify: `tests/test_chaptered_guide.py`

**Interfaces:**
- Consumes: `TranscriptSegment`, `slice_transcript` (Task 1); `render_timestamped` (Task 2); `Chapter`, `parse_chapters_json`, `build_table_of_contents`, `assemble_guide` (Task 3); `build_prompt`'s `.replace()` pattern (existing, `learn.py:122-124`).
- Produces: `ChapterDetectionFailed(Exception)`; `detect_chapters(client, title: str, segments: list[TranscriptSegment]) -> list[Chapter]` (raises `ChapterDetectionFailed`); `generate_overview(client, title: str, transcript: str) -> str` (never raises); `generate_chapter_section(client, video_title: str, number: int, chapter_title: str, transcript_slice: str) -> str` (never raises); `generate_training_guide(client, segments: list[TranscriptSegment], title: str) -> str` (raises `ChapterDetectionFailed`).

A fake Gemini client is used for every test in this task — no real network or API key is needed. The fake mirrors the real `google-genai` client's shape (`client.models.generate_content(model=..., contents=...) -> response` where `response.text` holds the result), so it exercises the same code paths `generate_guide` already uses against the real SDK.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_chaptered_guide.py`:

```python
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


def test_detect_chapters_raises_on_client_error():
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
    client = _FakeClient([RuntimeError("boom"), RuntimeError("boom again")])
    result = generate_overview(client, "My Video", "transcript")
    assert "# My Video" in result
    assert "Could not generate an overview" in result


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
    client = _FakeClient([RuntimeError("x"), RuntimeError("y"), RuntimeError("network down")])
    result = generate_chapter_section(client, "Title", 2, "Deep Dive", "transcript")
    assert result == (
        "### Chapter 2: Deep Dive\n\n"
        "*Could not generate this section (Gemini error: network down). "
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


def test_generate_training_guide_raises_when_detection_fails():
    client = _FakeClient([RuntimeError("boom")])
    with pytest.raises(ChapterDetectionFailed):
        generate_training_guide(client, _training_segments(), "My Video")
```

Add `import pytest` at the top of the test file if not already present (it already is, from the file's first line).

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_chaptered_guide.py -v`
Expected: the 11 new tests FAIL with `ImportError: cannot import name 'ChapterDetectionFailed' from 'learn'`.

- [ ] **Step 3: Implement in `learn.py`**

Add `import time` to the top imports, alongside the existing `import sys`.

Add directly after `assemble_guide` (from Task 3):

```python
class ChapterDetectionFailed(Exception):
    """Chapter detection failed or returned unusable data; caller should fall back."""


CHAPTER_DETECTION_PROMPT = """\
You are given the timestamped transcript of a long training/tutorial video \
titled "{title}". Identify the major topic sections (chapters) in this video.

Return ONLY a JSON array (no markdown fences, no commentary) of objects, \
each with:
- "start_seconds": the time in seconds where this chapter begins (a number)
- "title": a short descriptive title for the chapter (a string)

Rules:
- Identify 5 to 15 major chapters — group related content together, do not \
  create a chapter for every small subtopic.
- The first chapter must start at or near 0.
- Base start times on the [H:MM:SS] markers in the transcript below.

Transcript:
{transcript}
"""

OVERVIEW_PROMPT = """\
You are given the transcript of a long training video titled "{title}". \
Write the opening section of a training guide document in markdown.

Structure, exactly in this order:
1. `# {title}` as the top heading.
2. `## What you'll learn` — 2-4 sentences summarizing the whole video.
3. `## Prerequisites` — bullet list of tools, versions, accounts, and prior \
   knowledge assumed anywhere in the video.

Rules:
- Do NOT include timestamps or references to the video.
- Output pure markdown only, no preamble, no chapter content (chapters are \
  written separately).

Transcript:
{transcript}
"""

CHAPTER_SECTION_PROMPT = """\
You are writing one chapter of a training guide for the video titled \
"{video_title}". This chapter is "Chapter {number}: {chapter_title}".

Write this chapter's content in markdown, covering only the transcript \
excerpt below.

Structure:
1. `### Chapter {number}: {chapter_title}` as the heading.
2. If this chapter is hands-on/technical (commands, code, configuration \
   steps): numbered steps with exact commands or code in fenced code blocks.
3. If this chapter is conceptual/lecture content (explanations, \
   definitions, discussion): a short summary paragraph followed by a \
   `**Key points:**` bullet list.
4. Use whichever style — or a mix — best fits this chapter's actual content.

Rules:
- Do NOT include timestamps or references to the video.
- Output pure markdown only, no preamble.

Transcript excerpt:
{transcript}
"""


def _build_chapter_detection_prompt(title: str, timestamped_transcript: str) -> str:
    return CHAPTER_DETECTION_PROMPT.replace("{title}", title).replace(
        "{transcript}", timestamped_transcript
    )


def _build_overview_prompt(title: str, transcript: str) -> str:
    return OVERVIEW_PROMPT.replace("{title}", title).replace("{transcript}", transcript)


def _build_chapter_section_prompt(
    video_title: str, number: int, chapter_title: str, transcript: str
) -> str:
    return (
        CHAPTER_SECTION_PROMPT.replace("{video_title}", video_title)
        .replace("{number}", str(number))
        .replace("{chapter_title}", chapter_title)
        .replace("{transcript}", transcript)
    )


def detect_chapters(client, title: str, segments: "list[TranscriptSegment]") -> "list[Chapter]":
    """Ask Gemini to split a long transcript into major chapters.

    Raises ChapterDetectionFailed on any client error or unparseable
    response — a single attempt only, no retry, per the fallback design.
    """
    try:
        response = client.models.generate_content(
            model="gemini-flash-latest",
            contents=_build_chapter_detection_prompt(title, render_timestamped(segments)),
        )
        text = response.text or ""
    except Exception as exc:
        raise ChapterDetectionFailed(str(exc))

    chapters = parse_chapters_json(text)
    if not chapters:
        raise ChapterDetectionFailed("could not parse a chapter list from the response")
    return chapters


OVERVIEW_RETRY_ATTEMPTS = 2


def generate_overview(client, title: str, transcript: str) -> str:
    """Generate the guide's overview section. Never raises — degrades to a placeholder."""
    last_error = "unknown error"
    for attempt in range(OVERVIEW_RETRY_ATTEMPTS):
        try:
            response = client.models.generate_content(
                model="gemini-flash-latest",
                contents=_build_overview_prompt(title, transcript),
            )
            if response.text:
                return response.text
            last_error = "empty response"
        except Exception as exc:
            last_error = str(exc)
        if attempt < OVERVIEW_RETRY_ATTEMPTS - 1:
            time.sleep(2)
    return f"# {title}\n\n*Could not generate an overview for this video ({last_error}).*"


CHAPTER_RETRY_ATTEMPTS = 3
CHAPTER_RETRY_BACKOFF_SECONDS = 2
CHAPTER_RATE_LIMIT_DELAY_SECONDS = 1.5


def generate_chapter_section(
    client, video_title: str, number: int, chapter_title: str, transcript_slice: str
) -> str:
    """Generate one chapter's section. Never raises — degrades to a placeholder."""
    last_error = "unknown error"
    for attempt in range(CHAPTER_RETRY_ATTEMPTS):
        try:
            response = client.models.generate_content(
                model="gemini-flash-latest",
                contents=_build_chapter_section_prompt(
                    video_title, number, chapter_title, transcript_slice
                ),
            )
            if response.text:
                return response.text
            last_error = "empty response"
        except Exception as exc:
            last_error = str(exc)
        if attempt < CHAPTER_RETRY_ATTEMPTS - 1:
            time.sleep(CHAPTER_RETRY_BACKOFF_SECONDS * (attempt + 1))
    return (
        f"### Chapter {number}: {chapter_title}\n\n"
        f"*Could not generate this section (Gemini error: {last_error}). "
        "Re-run the tool to retry.*"
    )


def generate_training_guide(client, segments: "list[TranscriptSegment]", title: str) -> str:
    """Run the full chaptered pipeline and return the assembled guide markdown.

    Raises ChapterDetectionFailed if chapter detection fails — the caller
    is expected to fall back to the flat single-call guide in that case.
    """
    chapters = detect_chapters(client, title, segments)
    flat = flatten_transcript(segments)
    overview = generate_overview(client, title, flat)

    starts = [c.start for c in chapters] + [None]
    sections = []
    for i, chapter in enumerate(chapters):
        number = i + 1
        chapter_text = slice_transcript(segments, chapter.start, starts[i + 1])
        sections.append(
            generate_chapter_section(client, title, number, chapter.title, chapter_text)
        )
        if i < len(chapters) - 1:
            time.sleep(CHAPTER_RATE_LIMIT_DELAY_SECONDS)

    toc = build_table_of_contents(chapters)
    return assemble_guide(overview, toc, sections)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_chaptered_guide.py -v`
Expected: all 34 tests in the file PASS, pristine output (no warnings from real `time.sleep` calls — all patched out).

- [ ] **Step 5: Run the full suite to confirm no regressions**

Run: `python -m pytest -v`
Expected: 60 passed (49 from Task 3 + 11 new).

- [ ] **Step 6: Commit**

```bash
git add learn.py tests/test_chaptered_guide.py
git commit -m "feat: add chapter detection, overview, and per-chapter Gemini calls"
```

---

### Task 5: Wire into main(), update README, manual end-to-end verification

**Files:**
- Modify: `learn.py` (`fetch_transcript`'s return statement, and `main()`)
- Modify: `README.md`

**Interfaces:**
- Consumes: everything from Tasks 1-4 — `TranscriptSegment`, `flatten_transcript`, `is_long_transcript`, `ChapterDetectionFailed`, `generate_training_guide`, plus the existing `generate_guide`, `extract_video_id`, `fetch_title`, `LearnError`, `load_env`.
- Produces: the finished CLI behavior — `python learn.py <url>` auto-switches pipelines based on transcript length.

- [ ] **Step 1: Change `fetch_transcript`'s return type**

In `learn.py`, find `fetch_transcript`'s final line (currently `return " ".join(snippet.text for snippet in fetched)`) and replace it:

```python
    return [TranscriptSegment(s.start, s.text) for s in fetched]
```

Also update the function's docstring return-type mention and signature to reflect the new return type:

```python
def fetch_transcript(video_id: str) -> "list[TranscriptSegment]":
    """Return the video's transcript as a list of timestamped segments.

    Prefers English (the library picks manual captions over auto-generated
    ones); falls back to the first transcript in any language, since Gemini
    can translate.
    """
```

- [ ] **Step 2: Update `main()`**

Replace the current transcript-fetch-and-generate block in `main()`:

```python
        transcript = fetch_transcript(video_id)
        print("Generating guide with Gemini (this can take ~30 seconds)...")
        guide = generate_guide(transcript, title, api_key)
```

with:

```python
        segments = fetch_transcript(video_id)
        if is_long_transcript(segments):
            print(
                "Long video detected — generating a chaptered guide "
                "(this can take several minutes)..."
            )
            client = genai.Client(api_key=api_key)
            try:
                guide = generate_training_guide(client, segments, title)
            except ChapterDetectionFailed:
                print(
                    "Could not detect chapters — falling back to a single-pass guide.",
                    file=sys.stderr,
                )
                guide = generate_guide(flatten_transcript(segments), title, api_key)
        else:
            print("Generating guide with Gemini (this can take ~30 seconds)...")
            guide = generate_guide(flatten_transcript(segments), title, api_key)
```

- [ ] **Step 3: Run the full suite**

Run: `python -m pytest -v`
Expected: 60 passed, pristine output.

- [ ] **Step 4: Verify the short-video path still works (cheap, needs a real API key)**

Run: `python learn.py "https://www.youtube.com/watch?v=dQw4w9WgXcQ"`
Expected: `Generating guide with Gemini (this can take ~30 seconds)...` (the flat path — this video's transcript is well under 3,000 words), then `Guide saved to guides\...md`.

- [ ] **Step 5: Manual end-to-end run against a real long video**

Run: `python learn.py "https://www.youtube.com/watch?v=QoQBzR1NIqI"`
Expected: `Long video detected — generating a chaptered guide (this can take several minutes)...`, then (after several minutes, given ~4 hours of content and one Gemini call per chapter plus rate-limit delays) `Guide saved to guides\...md`.

- [ ] **Step 6: Review the generated guide's quality**

Open the saved file and check: overview section present (title, what you'll learn, prerequisites), table of contents with working-looking anchor links, 5-15 chapter sections each using steps-style or concept-style content as fits, no timestamps or video references anywhere, no unexpected placeholder sections (a placeholder appearing means a real Gemini call failed — check whether it's a one-off rate-limit blip worth re-running, or something to investigate before shipping).

- [ ] **Step 7: Update `README.md`**

Add a new subsection after the existing `## Usage` section (before `## Troubleshooting`):

```markdown
## Long videos (chaptered guides)

For videos with a long transcript (roughly 20+ minutes of speech), `learn.py`
automatically switches to a chaptered pipeline: it detects the video's major
topic sections, then generates each chapter's content separately. The result
is one guide file with a table of contents and numbered chapter sections,
instead of one flat set of steps.

This takes several minutes for a multi-hour video (one Gemini call per
chapter) and uses more of your free-tier quota than a short tutorial. If a
chapter's content couldn't be generated after retries, that section is
replaced with a note saying so — re-run the tool to try again.

Short videos are unaffected and still use the fast single-call path.
```

- [ ] **Step 8: Commit**

```bash
git add learn.py README.md
git commit -m "feat: wire chaptered pipeline into main() with automatic length-based fallback"
```

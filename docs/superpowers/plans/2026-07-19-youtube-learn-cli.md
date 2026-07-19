# `learn` YouTube-to-Guide CLI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Python CLI (`python learn.py <youtube-url>`) that fetches a YouTube video's transcript and uses the Gemini free tier to write a numbered step-by-step coding-tutorial guide, saved to `guides/<video-title>.md`.

**Architecture:** A single script `learn.py` with small pure functions (`extract_video_id`, `sanitize_filename`, `fetch_title`, `fetch_transcript`, `generate_guide`) wired together in `main()`. Expected failures raise `LearnError` and are printed to stderr with exit code 1 — no stack traces.

**Tech Stack:** Python 3.9+, `youtube-transcript-api` (v1.x), `google-genai`, `pytest`.

**Spec:** `docs/superpowers/specs/2026-07-19-youtube-learn-cli-design.md`

## Global Constraints

- Python 3.9+ (code uses `str.removeprefix`).
- Gemini model is exactly `gemini-2.5-flash`; API key read from env var `GEMINI_API_KEY`.
- Output guide has NO timestamps.
- Guides saved to `guides/<sanitized-title>.md`; directory created on first run.
- All expected errors: message to stderr, exit code 1, no traceback.
- Error message texts must match the spec's Error Handling table verbatim.

---

### Task 1: Project scaffolding + `extract_video_id`

**Files:**
- Create: `requirements.txt`
- Create: `.gitignore`
- Create: `learn.py`
- Test: `tests/test_url_parsing.py`

**Interfaces:**
- Produces: `extract_video_id(url: str) -> str` — returns an 11-char YouTube video ID or raises `ValueError("Could not find a YouTube video ID in that URL.")`. Later tasks import from `learn`.

- [ ] **Step 1: Create `requirements.txt` and `.gitignore`**

`requirements.txt`:

```
youtube-transcript-api>=1.0
google-genai>=1.0
pytest>=8.0
```

`.gitignore`:

```
__pycache__/
.venv/
*.pyc
```

- [ ] **Step 2: Install dependencies**

Run: `pip install -r requirements.txt`
Expected: all three packages install without error. (If `pip` is not on PATH, use `py -m pip install -r requirements.txt`.)

- [ ] **Step 3: Write the failing tests**

`tests/test_url_parsing.py`:

```python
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
```

Note: this file also gains `sanitize_filename` tests in Task 2 — it holds all pure-logic tests for the project.

- [ ] **Step 4: Run tests to verify they fail**

Run: `python -m pytest tests/test_url_parsing.py -v`
Expected: collection error — `ModuleNotFoundError: No module named 'learn'` (or `ImportError: cannot import name 'extract_video_id'`).

- [ ] **Step 5: Implement `extract_video_id` in `learn.py`**

```python
"""learn.py — turn a YouTube coding tutorial into a step-by-step guide."""

import re
from urllib.parse import parse_qs, urlparse

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def extract_video_id(url: str) -> str:
    """Return the 11-character video ID from a YouTube URL.

    Supports watch?v=, youtu.be/, and shorts/ forms, with extra query
    parameters. Raises ValueError for anything else.
    """
    parsed = urlparse(url.strip())
    host = parsed.netloc.lower().removeprefix("www.").removeprefix("m.")
    candidate = None
    if host == "youtu.be":
        candidate = parsed.path.lstrip("/").split("/")[0]
    elif host == "youtube.com":
        if parsed.path == "/watch":
            candidate = parse_qs(parsed.query).get("v", [None])[0]
        elif parsed.path.startswith("/shorts/"):
            candidate = parsed.path.split("/")[2]
    if candidate and _VIDEO_ID_RE.match(candidate):
        return candidate
    raise ValueError("Could not find a YouTube video ID in that URL.")
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `python -m pytest tests/test_url_parsing.py -v`
Expected: all 14 tests PASS.

- [ ] **Step 7: Commit**

```bash
git add requirements.txt .gitignore learn.py tests/test_url_parsing.py
git commit -m "feat: project scaffolding and YouTube URL parsing"
```

---

### Task 2: `sanitize_filename` + `fetch_title`

**Files:**
- Modify: `learn.py`
- Test: `tests/test_url_parsing.py`

**Interfaces:**
- Consumes: nothing from Task 1 (independent functions in the same file).
- Produces: `sanitize_filename(title: str) -> str` — filesystem-safe name, never empty. `fetch_title(video_id: str) -> str` — video title via YouTube oEmbed, falling back to the video ID on any failure.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_url_parsing.py`:

```python
from learn import sanitize_filename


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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_url_parsing.py -v`
Expected: the 7 new tests FAIL with `ImportError: cannot import name 'sanitize_filename'`.

- [ ] **Step 3: Implement both functions in `learn.py`**

Add to the imports at the top:

```python
import json
import urllib.parse
import urllib.request
```

Add after `extract_video_id`:

```python
def sanitize_filename(title: str) -> str:
    """Make a title safe to use as a Windows/Unix filename."""
    cleaned = re.sub(r'[<>:"/\\|?*]', "", title)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().rstrip(".")
    return cleaned[:120] or "untitled"


def fetch_title(video_id: str) -> str:
    """Fetch the video title via YouTube's public oEmbed endpoint.

    No API key required. Falls back to the video ID on any failure so a
    broken title lookup never blocks guide generation.
    """
    watch_url = urllib.parse.quote(
        f"https://www.youtube.com/watch?v={video_id}", safe=""
    )
    oembed_url = f"https://www.youtube.com/oembed?format=json&url={watch_url}"
    try:
        with urllib.request.urlopen(oembed_url, timeout=10) as resp:
            return json.load(resp)["title"]
    except Exception:
        return video_id
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_url_parsing.py -v`
Expected: all 21 tests PASS.

- [ ] **Step 5: Spot-check `fetch_title` against the live endpoint**

Run: `python -c "from learn import fetch_title; print(fetch_title('dQw4w9WgXcQ'))"`
Expected: prints a real title containing "Never Gonna Give You Up". (If offline, it prints `dQw4w9WgXcQ` — the fallback working as designed.)

- [ ] **Step 6: Commit**

```bash
git add learn.py tests/test_url_parsing.py
git commit -m "feat: filename sanitization and oEmbed title lookup"
```

---

### Task 3: `fetch_transcript`

**Files:**
- Modify: `learn.py`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: `LearnError(Exception)` — the expected-failure type `main()` catches. `fetch_transcript(video_id: str) -> str` — full transcript as one plain-text string; raises `LearnError("This video has no transcript available.")` when no captions exist.

No unit tests (network-dependent; per spec, verified live here and end-to-end in Task 5).

- [ ] **Step 1: Implement `LearnError` and `fetch_transcript` in `learn.py`**

Add to the imports:

```python
from youtube_transcript_api import (
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
    YouTubeTranscriptApi,
)
```

Add after `fetch_title`:

```python
class LearnError(Exception):
    """An expected failure whose message is shown to the user without a traceback."""


def fetch_transcript(video_id: str) -> str:
    """Return the video's transcript as plain text.

    Prefers English (the library picks manual captions over auto-generated
    ones); falls back to the first transcript in any language, since Gemini
    can translate.
    """
    api = YouTubeTranscriptApi()
    try:
        try:
            fetched = api.fetch(video_id, languages=["en"])
        except NoTranscriptFound:
            fetched = next(iter(api.list(video_id))).fetch()
    except (TranscriptsDisabled, NoTranscriptFound, VideoUnavailable, StopIteration):
        raise LearnError("This video has no transcript available.")
    return " ".join(snippet.text for snippet in fetched)
```

- [ ] **Step 2: Verify against a real video**

Run: `python -c "from learn import fetch_transcript; t = fetch_transcript('dQw4w9WgXcQ'); print(len(t), t[:80])"`
Expected: a length in the hundreds and the opening lyrics — no exception.

- [ ] **Step 3: Verify the no-captions error path**

Run in a bash shell (heredoc):

```bash
python - <<'EOF'
from learn import fetch_transcript, LearnError
try:
    fetch_transcript("00000000000")
    print("FAIL: expected LearnError")
except LearnError as e:
    print("OK:", e)
EOF
```

Expected: `OK: This video has no transcript available.`

- [ ] **Step 4: Commit**

```bash
git add learn.py
git commit -m "feat: transcript fetching with language fallback"
```

---

### Task 4: `generate_guide` + `main()` CLI wiring

**Files:**
- Modify: `learn.py`

**Interfaces:**
- Consumes: `extract_video_id`, `fetch_title`, `sanitize_filename`, `fetch_transcript`, `LearnError` — exactly as defined in Tasks 1–3.
- Produces: `generate_guide(transcript: str, title: str, api_key: str) -> str` and `main() -> None`; script becomes runnable via `python learn.py <url>`.

- [ ] **Step 1: Implement `generate_guide` in `learn.py`**

Add to the imports:

```python
import os
import sys
from pathlib import Path

from google import genai
from google.genai import errors as genai_errors
```

Add after `fetch_transcript`:

```python
GUIDE_PROMPT = """\
You are given the transcript of a YouTube coding/tech tutorial titled
"{title}". Write a step-by-step guide in markdown so a developer can follow
the tutorial without watching the video.

Structure, exactly in this order:
1. `# {title}` as the top heading.
2. `## What you'll build` — 2-4 sentences.
3. `## Prerequisites` — bullet list of tools, versions, accounts, and prior
   knowledge the video assumes.
4. `## Steps` — numbered steps (`### Step 1: ...`). Each step states the
   action, then any exact commands or code from the tutorial in fenced code
   blocks with the right language tag. Reconstruct code the speaker describes
   verbally as faithfully as you can.
5. `## Tips` — only if the video contains warnings or gotchas; otherwise omit.

Rules:
- Do NOT include timestamps or references to the video ("as shown at 12:34",
  "the presenter says") — write it as a standalone guide.
- Skip intros, sponsor segments, subscribe reminders, and filler.
- Keep tool names and versions exactly as stated in the transcript.
- Output pure markdown only, no preamble.

Transcript:
{transcript}
"""


def generate_guide(transcript: str, title: str, api_key: str) -> str:
    """Turn a transcript into a markdown guide using Gemini."""
    client = genai.Client(api_key=api_key)
    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=GUIDE_PROMPT.format(title=title, transcript=transcript),
        )
    except genai_errors.APIError as exc:
        if exc.code == 429:
            raise LearnError("Free tier limit reached — try again in a minute.")
        if exc.code in (401, 403):
            raise LearnError("API key was rejected — check GEMINI_API_KEY.")
        raise LearnError(f"Gemini API error: {exc.message}")
    if not response.text:
        raise LearnError("Gemini returned an empty response — try again.")
    return response.text
```

- [ ] **Step 2: Implement `main()` at the bottom of `learn.py`**

```python
def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python learn.py <youtube-url>", file=sys.stderr)
        sys.exit(1)

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print(
            "GEMINI_API_KEY is not set.\n"
            "Get a free key at https://aistudio.google.com/apikey then run:\n"
            '  PowerShell:  $env:GEMINI_API_KEY = "your-key"\n'
            "  bash/zsh:    export GEMINI_API_KEY=your-key",
            file=sys.stderr,
        )
        sys.exit(1)

    try:
        video_id = extract_video_id(sys.argv[1])
        title = fetch_title(video_id)
        print(f"Fetching transcript for: {title}")
        transcript = fetch_transcript(video_id)
        print("Generating guide with Gemini (this can take ~30 seconds)...")
        guide = generate_guide(transcript, title, api_key)
    except (ValueError, LearnError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    except OSError as exc:
        print(f"Network error: {exc}", file=sys.stderr)
        sys.exit(1)

    out_dir = Path("guides")
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / f"{sanitize_filename(title)}.md"
    out_path.write_text(guide, encoding="utf-8")
    print(f"Guide saved to {out_path}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Verify the cheap error paths (no API key needed)**

Run: `python learn.py`
Expected: `Usage: python learn.py <youtube-url>` on stderr, exit code 1.

Run: `python learn.py "https://vimeo.com/123"`
Expected: either the GEMINI_API_KEY setup message (if the key is unset — key check runs first) or `Could not find a YouTube video ID in that URL.` Exit code 1 in both cases.

- [ ] **Step 4: Run the full test suite**

Run: `python -m pytest -v`
Expected: all 21 tests still PASS (imports at module top must not break test collection).

- [ ] **Step 5: Commit**

```bash
git add learn.py
git commit -m "feat: Gemini guide generation and CLI entry point"
```

---

### Task 5: README + manual end-to-end verification

**Files:**
- Create: `README.md`

**Interfaces:**
- Consumes: the finished CLI from Task 4.
- Produces: user-facing docs; verified working tool.

- [ ] **Step 1: Write `README.md`**

```markdown
# learn — YouTube tutorial to step-by-step guide

Turn a YouTube coding tutorial into a markdown step-by-step guide you can
follow without watching the video.

## Setup

1. Install Python 3.9+ and the dependencies:

   ```
   pip install -r requirements.txt
   ```

2. Get a **free** Gemini API key at <https://aistudio.google.com/apikey>
   (Google account required, no credit card).

3. Set the key in your shell:

   ```powershell
   # PowerShell (current session)
   $env:GEMINI_API_KEY = "your-key"

   # PowerShell (permanent)
   [Environment]::SetEnvironmentVariable("GEMINI_API_KEY", "your-key", "User")
   ```

   ```bash
   # bash/zsh
   export GEMINI_API_KEY=your-key
   ```

## Usage

```
python learn.py "https://www.youtube.com/watch?v=VIDEO_ID"
```

The guide is saved to `guides/<video title>.md`.

## Troubleshooting

- **"This video has no transcript available."** — the video has captions
  disabled; try another video.
- **"Free tier limit reached"** — the Gemini free tier allows a limited
  number of requests per minute/day; wait and retry.
- **"API key was rejected"** — re-check `GEMINI_API_KEY` is set in the
  *current* shell: `echo $env:GEMINI_API_KEY` (PowerShell).
```

- [ ] **Step 2: Manual end-to-end run**

Requires `GEMINI_API_KEY` to be set (ask the user for their key or to run this step themselves — never commit the key).

Run: `python learn.py "https://www.youtube.com/watch?v=rfscVS0vtbw"` (freeCodeCamp "Learn Python - Full Course", a long real coding tutorial; any coding tutorial the user prefers also works)
Expected: progress messages, then `Guide saved to guides\<title>.md`.

- [ ] **Step 3: Review guide quality**

Open the generated file and check: intro + prerequisites present, steps numbered with code blocks, no timestamps, no "the presenter says" phrasing. If quality is poor, adjust `GUIDE_PROMPT` wording and rerun — commit any prompt change.

- [ ] **Step 4: Keep generated guides out of version control**

Guides are the user's personal learning output, not project source:

Append `guides/` to `.gitignore`.

- [ ] **Step 5: Commit**

```bash
git add README.md .gitignore
git commit -m "docs: README with setup and troubleshooting"
```

# Local Ollama Fallback Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a local Ollama fallback to `learn.py` so any Gemini call failure (rate limit, network error, bad key, empty response) tries a locally-running model before the tool gives up or degrades to a placeholder.

**Architecture:** One new helper, `generate_with_ollama(prompt, model=None)`, posts to Ollama's local REST API via stdlib `urllib.request`. All four existing Gemini call sites (`generate_guide`, `detect_chapters`, `generate_overview`, `generate_chapter_section`) call it exactly once, after Gemini's own retries are exhausted, before their existing failure path (raise / placeholder).

**Tech Stack:** Python 3.9+, stdlib `urllib.request`/`urllib.error`/`json` only — no new dependency.

## Global Constraints

- No new pip dependency — Ollama calls use stdlib `urllib.request`/`urllib.error`.
- `OLLAMA_URL = "http://localhost:11434/api/generate"` (fixed, not configurable).
- Default model is `"llama3.1:8b"`; overridable via the `OLLAMA_MODEL` environment variable, read **at call time** (not cached at import time) so tests and `.env` overrides both work — matches the existing `GEMINI_API_KEY` precedence (shell env wins over `.env`).
- Ollama request timeout is 300 seconds (chapter-slice prompts can be long).
- Ollama is tried **at most once** per failure — no retry on the Ollama call itself.
- Ollama is tried only **after** Gemini's own existing retry policy is exhausted (or immediately, for the two call sites that retry zero times today: `generate_guide`, `detect_chapters`).
- Successful Ollama text is used exactly like a successful Gemini response — no "generated via fallback" marker anywhere in guide output.
- Existing Gemini retry counts, backoff timing, and prompt text are unchanged.
- Python 3.9+ string-quoted type hints (`"list[X]"`, `"X | None"`), matching the existing codebase convention — no bare PEP 604/585 syntax.

---

### Task 1: Ollama fallback helper

**Files:**
- Modify: `e:\Learning\Learn-Faster\learn.py` (imports, and new code inserted after the `ChapterDetectionFailed` class, before `CHAPTER_DETECTION_PROMPT`)
- Create: `e:\Learning\Learn-Faster\tests\test_ollama_fallback.py`

**Interfaces:**
- Produces: `class OllamaUnavailable(Exception)` — raised by `generate_with_ollama` when Ollama can't serve the request.
- Produces: `def generate_with_ollama(prompt: str, model: "str | None" = None) -> str` — POSTs to Ollama, returns the generated text, raises `OllamaUnavailable` on failure. Tasks 2-5 call this with no `model` argument (using the default).
- Produces: `OLLAMA_URL: str` and `OLLAMA_DEFAULT_MODEL: str` module constants.

- [ ] **Step 1: Write the failing tests**

Create `e:\Learning\Learn-Faster\tests\test_ollama_fallback.py`:

```python
import json
import urllib.error
import urllib.request

import pytest

from learn import OllamaUnavailable, generate_with_ollama


class _FakeHttpResponse:
    def __init__(self, payload: dict):
        self._payload = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_generate_with_ollama_returns_response_text(monkeypatch):
    def _urlopen(request, timeout=None):
        return _FakeHttpResponse({"response": "Ollama says hi."})

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    assert generate_with_ollama("prompt") == "Ollama says hi."


def test_generate_with_ollama_sends_default_model_and_prompt(monkeypatch):
    captured = {}

    def _urlopen(request, timeout=None):
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return _FakeHttpResponse({"response": "ok"})

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    generate_with_ollama("hello world")
    assert captured["body"] == {
        "model": "llama3.1:8b",
        "prompt": "hello world",
        "stream": False,
    }
    assert captured["timeout"] == 300


def test_generate_with_ollama_uses_env_model_override(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "mistral")
    captured = {}

    def _urlopen(request, timeout=None):
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return _FakeHttpResponse({"response": "ok"})

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    generate_with_ollama("prompt")
    assert captured["body"]["model"] == "mistral"


def test_generate_with_ollama_connection_refused_raises_unavailable(monkeypatch):
    def _urlopen(request, timeout=None):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    with pytest.raises(OllamaUnavailable, match="ollama serve"):
        generate_with_ollama("prompt")


def test_generate_with_ollama_model_not_found_raises_unavailable(monkeypatch):
    def _urlopen(request, timeout=None):
        raise urllib.error.HTTPError(
            "http://localhost:11434/api/generate", 404, "not found", None, None
        )

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    with pytest.raises(OllamaUnavailable, match=r"ollama pull llama3\.1:8b"):
        generate_with_ollama("prompt")


def test_generate_with_ollama_other_http_error_raises_unavailable(monkeypatch):
    def _urlopen(request, timeout=None):
        raise urllib.error.HTTPError(
            "http://localhost:11434/api/generate", 500, "server error", None, None
        )

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    with pytest.raises(OllamaUnavailable, match="HTTP 500"):
        generate_with_ollama("prompt")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ollama_fallback.py -v`
Expected: FAIL with `ImportError: cannot import name 'OllamaUnavailable' from 'learn'` (or `generate_with_ollama`).

- [ ] **Step 3: Add the `urllib.error` import**

In `e:\Learning\Learn-Faster\learn.py`, the top of the file currently reads:

```python
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
```

Change to:

```python
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
```

- [ ] **Step 4: Add the Ollama fallback helper**

In `e:\Learning\Learn-Faster\learn.py`, find:

```python
class ChapterDetectionFailed(Exception):
    """Chapter detection failed or returned unusable data; caller should fall back."""


CHAPTER_DETECTION_PROMPT = """\
```

Insert the new code between the `ChapterDetectionFailed` class and `CHAPTER_DETECTION_PROMPT`, so it reads:

```python
class ChapterDetectionFailed(Exception):
    """Chapter detection failed or returned unusable data; caller should fall back."""


OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_DEFAULT_MODEL = "llama3.1:8b"


class OllamaUnavailable(Exception):
    """Local Ollama could not serve the fallback request."""


def generate_with_ollama(prompt: str, model: "str | None" = None) -> str:
    """Call local Ollama as a last-resort fallback when Gemini fails.

    Tried once, with no retry. Raises OllamaUnavailable with a specific,
    actionable message when Ollama isn't running or the model isn't pulled.
    """
    if model is None:
        model = os.environ.get("OLLAMA_MODEL", OLLAMA_DEFAULT_MODEL)
    payload = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode(
        "utf-8"
    )
    request = urllib.request.Request(
        OLLAMA_URL, data=payload, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=300) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise OllamaUnavailable(
                f"Ollama model '{model}' not found — pull it with `ollama pull {model}`."
            )
        raise OllamaUnavailable(f"Ollama request failed: HTTP {exc.code}")
    except urllib.error.URLError:
        raise OllamaUnavailable("Ollama isn't running — start it with `ollama serve`.")
    return data["response"]


CHAPTER_DETECTION_PROMPT = """\
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_ollama_fallback.py -v`
Expected: 6 passed

- [ ] **Step 6: Commit**

```bash
git add learn.py tests/test_ollama_fallback.py
git commit -m "feat: add local Ollama fallback helper for Gemini failures"
```

---

### Task 2: Wire fallback into the flat-path guide generator

**Files:**
- Modify: `e:\Learning\Learn-Faster\learn.py` (`generate_guide`)
- Modify: `e:\Learning\Learn-Faster\tests\test_ollama_fallback.py`

**Interfaces:**
- Consumes: `generate_with_ollama(prompt: str) -> str`, `OllamaUnavailable` from Task 1.
- Produces: no new interface — `generate_guide`'s signature (`generate_guide(transcript: str, title: str, api_key: str) -> str`) is unchanged; only its failure behavior changes.

- [ ] **Step 1: Write the failing tests**

Append to `e:\Learning\Learn-Faster\tests\test_ollama_fallback.py`:

```python
from google.genai import errors as genai_errors

from learn import LearnError, generate_guide


class _FakeGeminiResponse:
    def __init__(self, text):
        self.text = text


class _FakeGeminiModels:
    def __init__(self, responses):
        self._responses = list(responses)

    def generate_content(self, model, contents):
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return _FakeGeminiResponse(item)


class _FakeGenaiClient:
    def __init__(self, responses):
        self.models = _FakeGeminiModels(responses)


def test_generate_guide_returns_gemini_text_when_gemini_succeeds(monkeypatch):
    monkeypatch.setattr(
        "learn.genai.Client",
        lambda api_key: _FakeGenaiClient(["# Guide\n\nContent."]),
    )
    assert generate_guide("transcript", "Title", "key") == "# Guide\n\nContent."


def test_generate_guide_falls_back_to_ollama_on_gemini_429(monkeypatch):
    monkeypatch.setattr(
        "learn.genai.Client",
        lambda api_key: _FakeGenaiClient(
            [genai_errors.APIError(429, {"error": {"message": "quota"}})]
        ),
    )

    def _urlopen(request, timeout=None):
        return _FakeHttpResponse({"response": "Local guide text."})

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    assert generate_guide("transcript", "Title", "key") == "Local guide text."


def test_generate_guide_raises_combined_error_when_both_fail(monkeypatch):
    monkeypatch.setattr(
        "learn.genai.Client",
        lambda api_key: _FakeGenaiClient([RuntimeError("network down")]),
    )

    def _urlopen(request, timeout=None):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    with pytest.raises(LearnError) as excinfo:
        generate_guide("transcript", "Title", "key")
    assert "network down" in str(excinfo.value)
    assert "ollama serve" in str(excinfo.value)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ollama_fallback.py -v`
Expected: the 3 new tests FAIL (Gemini failure currently raises `LearnError` immediately, never calling Ollama)

- [ ] **Step 3: Wire the fallback into `generate_guide`**

In `e:\Learning\Learn-Faster\learn.py`, find:

```python
def generate_guide(transcript: str, title: str, api_key: str) -> str:
    """Turn a transcript into a markdown guide using Gemini."""
    client = genai.Client(api_key=api_key)
    try:
        response = client.models.generate_content(
            model="gemini-flash-latest",
            contents=build_prompt(title, transcript),
        )
    except genai_errors.APIError as exc:
        if exc.code == 429:
            raise LearnError("Free tier limit reached — try again in a minute.")
        if exc.code in (401, 403):
            raise LearnError("API key was rejected — check GEMINI_API_KEY.")
        raise LearnError(f"Gemini API error: {exc.message}")
    except Exception as exc:
        raise LearnError(f"Gemini request failed: {exc}")
    if not response.text:
        raise LearnError("Gemini returned an empty response — try again.")
    return response.text
```

Replace with:

```python
def generate_guide(transcript: str, title: str, api_key: str) -> str:
    """Turn a transcript into a guide using Gemini, falling back to local Ollama on failure."""
    client = genai.Client(api_key=api_key)
    prompt = build_prompt(title, transcript)
    gemini_reason = None
    try:
        response = client.models.generate_content(
            model="gemini-flash-latest",
            contents=prompt,
        )
        if response.text:
            return response.text
        gemini_reason = "Gemini returned an empty response"
    except genai_errors.APIError as exc:
        if exc.code == 429:
            gemini_reason = "Free tier limit reached"
        elif exc.code in (401, 403):
            gemini_reason = "API key was rejected"
        else:
            gemini_reason = f"Gemini API error: {exc.message}"
    except Exception as exc:
        gemini_reason = f"Gemini request failed: {exc}"

    try:
        return generate_with_ollama(prompt)
    except OllamaUnavailable as ollama_exc:
        raise LearnError(f"{gemini_reason} and {ollama_exc}")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ollama_fallback.py -v`
Expected: 9 passed (6 from Task 1 + 3 new)

- [ ] **Step 5: Run the full suite to check for regressions**

Run: `python -m pytest -v`
Expected: all tests pass (69 = 60 existing + 9 new)

- [ ] **Step 6: Commit**

```bash
git add learn.py tests/test_ollama_fallback.py
git commit -m "feat: fall back to Ollama when the flat-path guide generator fails"
```

---

### Task 3: Wire fallback into chapter detection

**Files:**
- Modify: `e:\Learning\Learn-Faster\learn.py` (`detect_chapters`)
- Modify: `e:\Learning\Learn-Faster\tests\test_chaptered_guide.py`

**Interfaces:**
- Consumes: `generate_with_ollama(prompt: str) -> str`, `OllamaUnavailable` from Task 1.
- Produces: no new interface — `detect_chapters`'s signature (`detect_chapters(client, title: str, segments: "list[TranscriptSegment]") -> "list[Chapter]"`) is unchanged; only its failure behavior changes (still raises `ChapterDetectionFailed`, message now may include the Ollama reason too).

- [ ] **Step 1: Update existing tests for determinism and write the new failing tests**

Two existing tests in `e:\Learning\Learn-Faster\tests\test_chaptered_guide.py` currently trigger a Gemini failure with no mock for Ollama; once Task 3's code change lands, those tests would make a real (unmocked) network call to `localhost:11434`. Make them deterministic first.

Find:

```python
def test_detect_chapters_raises_on_client_error():
    client = _FakeClient([RuntimeError("boom")])
    with pytest.raises(ChapterDetectionFailed):
        detect_chapters(client, "Title", _training_segments())
```

Replace with:

```python
def test_detect_chapters_raises_on_client_error(monkeypatch):
    def _urlopen(request, timeout=None):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    client = _FakeClient([RuntimeError("boom")])
    with pytest.raises(ChapterDetectionFailed):
        detect_chapters(client, "Title", _training_segments())
```

Find:

```python
def test_generate_training_guide_raises_when_detection_fails():
    client = _FakeClient([RuntimeError("boom")])
    with pytest.raises(ChapterDetectionFailed):
        generate_training_guide(client, _training_segments(), "My Video")
```

Replace with:

```python
def test_generate_training_guide_raises_when_detection_fails(monkeypatch):
    def _urlopen(request, timeout=None):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    client = _FakeClient([RuntimeError("boom")])
    with pytest.raises(ChapterDetectionFailed):
        generate_training_guide(client, _training_segments(), "My Video")
```

Add the `urllib` imports at the top of the file. Find:

```python
from learn import (
    CHAPTER_THRESHOLD_WORDS,
    TranscriptSegment,
    flatten_transcript,
    format_timestamp,
    is_long_transcript,
    render_timestamped,
    slice_transcript,
)
```

Replace with:

```python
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
```

Now append two new tests to the end of `e:\Learning\Learn-Faster\tests\test_chaptered_guide.py`:

```python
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


def test_detect_chapters_raises_combined_error_when_both_fail(monkeypatch):
    def _urlopen(request, timeout=None):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    client = _FakeClient([RuntimeError("boom")])
    with pytest.raises(ChapterDetectionFailed) as excinfo:
        detect_chapters(client, "Title", _training_segments())
    assert "boom" in str(excinfo.value)
    assert "ollama serve" in str(excinfo.value)
```

- [ ] **Step 2: Run tests to verify the new ones fail**

Run: `python -m pytest tests/test_chaptered_guide.py -v`
Expected: `test_detect_chapters_falls_back_to_ollama_on_gemini_failure` and `test_detect_chapters_raises_combined_error_when_both_fail` FAIL (fallback not wired yet); the two updated tests PASS unchanged (their assertions don't depend on the new behavior).

- [ ] **Step 3: Wire the fallback into `detect_chapters`**

In `e:\Learning\Learn-Faster\learn.py`, find:

```python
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
```

Replace with:

```python
def detect_chapters(client, title: str, segments: "list[TranscriptSegment]") -> "list[Chapter]":
    """Ask Gemini to split a long transcript into major chapters.

    On any Gemini failure, tries local Ollama once before raising
    ChapterDetectionFailed — a single attempt each, no retry, per the
    fallback design.
    """
    prompt = _build_chapter_detection_prompt(title, render_timestamped(segments))
    try:
        response = client.models.generate_content(
            model="gemini-flash-latest",
            contents=prompt,
        )
        text = response.text or ""
    except Exception as exc:
        try:
            text = generate_with_ollama(prompt)
        except OllamaUnavailable as ollama_exc:
            raise ChapterDetectionFailed(f"{exc} and {ollama_exc}")

    chapters = parse_chapters_json(text)
    if not chapters:
        raise ChapterDetectionFailed("could not parse a chapter list from the response")
    return chapters
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_chaptered_guide.py -v`
Expected: all pass (36 = 34 previous + 2 new)

- [ ] **Step 5: Run the full suite to check for regressions**

Run: `python -m pytest -v`
Expected: all tests pass (71 = 69 from Task 2 + 2 new)

- [ ] **Step 6: Commit**

```bash
git add learn.py tests/test_chaptered_guide.py
git commit -m "feat: fall back to Ollama when chapter detection fails"
```

---

### Task 4: Wire fallback into overview generation

**Files:**
- Modify: `e:\Learning\Learn-Faster\learn.py` (`generate_overview`)
- Modify: `e:\Learning\Learn-Faster\tests\test_chaptered_guide.py`

**Interfaces:**
- Consumes: `generate_with_ollama(prompt: str) -> str`, `OllamaUnavailable` from Task 1.
- Produces: no new interface — `generate_overview`'s signature (`generate_overview(client, title: str, transcript: str) -> str`) is unchanged; it still never raises, only the placeholder text gains the Ollama reason when both fail.

- [ ] **Step 1: Update the existing placeholder test for determinism and write the new failing test**

Find:

```python
def test_generate_overview_placeholder_after_two_failures(monkeypatch):
    monkeypatch.setattr("learn.time.sleep", lambda _seconds: None)
    client = _FakeClient([RuntimeError("boom"), RuntimeError("boom again")])
    result = generate_overview(client, "My Video", "transcript")
    assert "# My Video" in result
    assert "Could not generate an overview" in result
```

Replace with:

```python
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
```

Append a new test to the end of the file:

```python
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
```

- [ ] **Step 2: Run tests to verify the new one fails and the updated one fails on the new assertion**

Run: `python -m pytest tests/test_chaptered_guide.py -v`
Expected: `test_generate_overview_falls_back_to_ollama_after_retries_exhausted` FAILS (fallback not wired); `test_generate_overview_placeholder_after_two_failures` FAILS on the new `"ollama serve" in result` assertion (fallback not wired, so no Ollama reason appears in the placeholder yet).

- [ ] **Step 3: Wire the fallback into `generate_overview`**

In `e:\Learning\Learn-Faster\learn.py`, find:

```python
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
```

Replace with:

```python
def generate_overview(client, title: str, transcript: str) -> str:
    """Generate the guide's overview section. Never raises — degrades to a placeholder."""
    last_error = "unknown error"
    prompt = _build_overview_prompt(title, transcript)
    for attempt in range(OVERVIEW_RETRY_ATTEMPTS):
        try:
            response = client.models.generate_content(
                model="gemini-flash-latest",
                contents=prompt,
            )
            if response.text:
                return response.text
            last_error = "empty response"
        except Exception as exc:
            last_error = str(exc)
        if attempt < OVERVIEW_RETRY_ATTEMPTS - 1:
            time.sleep(2)

    try:
        return generate_with_ollama(prompt)
    except OllamaUnavailable as ollama_exc:
        return (
            f"# {title}\n\n*Could not generate an overview for this video "
            f"({last_error}) and {ollama_exc}*"
        )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_chaptered_guide.py -v`
Expected: all pass (37 = 36 from Task 3 + 1 new)

- [ ] **Step 5: Run the full suite to check for regressions**

Run: `python -m pytest -v`
Expected: all tests pass (72 = 71 from Task 3 + 1 new)

- [ ] **Step 6: Commit**

```bash
git add learn.py tests/test_chaptered_guide.py
git commit -m "feat: fall back to Ollama when overview generation fails"
```

---

### Task 5: Wire fallback into per-chapter generation

**Files:**
- Modify: `e:\Learning\Learn-Faster\learn.py` (`generate_chapter_section`)
- Modify: `e:\Learning\Learn-Faster\tests\test_chaptered_guide.py`

**Interfaces:**
- Consumes: `generate_with_ollama(prompt: str) -> str`, `OllamaUnavailable` from Task 1.
- Produces: no new interface — `generate_chapter_section`'s signature (`generate_chapter_section(client, video_title: str, number: int, chapter_title: str, transcript_slice: str) -> str`) is unchanged; it still never raises, only the placeholder text gains the Ollama reason when both fail.

- [ ] **Step 1: Update the existing placeholder test for determinism and write the new failing test**

Find:

```python
def test_generate_chapter_section_placeholder_after_three_failures(monkeypatch):
    monkeypatch.setattr("learn.time.sleep", lambda _seconds: None)
    client = _FakeClient([RuntimeError("x"), RuntimeError("y"), RuntimeError("network down")])
    result = generate_chapter_section(client, "Title", 2, "Deep Dive", "transcript")
    assert result == (
        "### Chapter 2: Deep Dive\n\n"
        "*Could not generate this section (Gemini error: network down). "
        "Re-run the tool to retry.*"
    )
```

Replace with:

```python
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
```

Append a new test to the end of the file:

```python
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
```

- [ ] **Step 2: Run tests to verify the new one fails and the updated one fails on the new message**

Run: `python -m pytest tests/test_chaptered_guide.py -v`
Expected: `test_generate_chapter_section_falls_back_to_ollama_after_retries_exhausted` FAILS; `test_generate_chapter_section_placeholder_after_three_failures` FAILS (placeholder text doesn't yet include the Ollama reason).

- [ ] **Step 3: Wire the fallback into `generate_chapter_section`**

In `e:\Learning\Learn-Faster\learn.py`, find:

```python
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
```

Replace with:

```python
def generate_chapter_section(
    client, video_title: str, number: int, chapter_title: str, transcript_slice: str
) -> str:
    """Generate one chapter's section. Never raises — degrades to a placeholder."""
    last_error = "unknown error"
    prompt = _build_chapter_section_prompt(
        video_title, number, chapter_title, transcript_slice
    )
    for attempt in range(CHAPTER_RETRY_ATTEMPTS):
        try:
            response = client.models.generate_content(
                model="gemini-flash-latest",
                contents=prompt,
            )
            if response.text:
                return response.text
            last_error = "empty response"
        except Exception as exc:
            last_error = str(exc)
        if attempt < CHAPTER_RETRY_ATTEMPTS - 1:
            time.sleep(CHAPTER_RETRY_BACKOFF_SECONDS * (attempt + 1))

    try:
        return generate_with_ollama(prompt)
    except OllamaUnavailable as ollama_exc:
        return (
            f"### Chapter {number}: {chapter_title}\n\n"
            f"*Could not generate this section (Gemini error: {last_error}) "
            f"and {ollama_exc} Re-run the tool to retry.*"
        )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_chaptered_guide.py -v`
Expected: all pass (39 = 37 from Task 4 + 2 new)

- [ ] **Step 5: Run the full suite to check for regressions**

Run: `python -m pytest -v`
Expected: all tests pass (74 = 72 from Task 4 + 2 new)

- [ ] **Step 6: Commit**

```bash
git add learn.py tests/test_chaptered_guide.py
git commit -m "feat: fall back to Ollama when per-chapter generation fails"
```

---

### Task 6: Document the Ollama fallback in the README

**Files:**
- Modify: `e:\Learning\Learn-Faster\README.md`

**Interfaces:**
- Consumes: none (documentation only).
- Produces: none.

- [ ] **Step 1: Add a new README section**

In `e:\Learning\Learn-Faster\README.md`, find:

```markdown
Short videos are unaffected and still use the fast single-call path.

## Troubleshooting
```

Replace with:

```markdown
Short videos are unaffected and still use the fast single-call path.

## Local fallback with Ollama

If every Gemini call in a step fails (free-tier limit reached, network
error, bad key, or an empty response), `learn.py` automatically tries a
locally-running [Ollama](https://ollama.com) model before giving up. This
means a multi-hour training video can keep going on local inference instead
of losing chapters once your daily Gemini quota runs out.

To use it:

1. Install Ollama from <https://ollama.com>.
2. Pull the default model: `ollama pull llama3.1:8b` (or set `OLLAMA_MODEL`
   in `.env`/your shell to a model you already have).
3. Make sure Ollama is running (`ollama serve`, or the Ollama desktop app).

If Ollama isn't running or the model isn't pulled when a fallback is
needed, the error message (or, for a chapter, the placeholder text) tells
you exactly what to run — `ollama serve` or `ollama pull <model>`.

## Troubleshooting
```

- [ ] **Step 2: Commit**

```bash
git add README.md
git commit -m "docs: document the local Ollama fallback"
```

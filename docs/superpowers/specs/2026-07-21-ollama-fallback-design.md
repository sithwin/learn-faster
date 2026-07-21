# Design: Local Ollama Fallback on Gemini Failure

**Date:** 2026-07-21
**Status:** Approved

## Purpose

`learn.py` currently fails outright (flat path) or degrades to placeholder
text (chaptered path) whenever a Gemini call fails — most commonly the free
tier's rate limit. This adds a local Ollama fallback so a Gemini failure
tries a locally-running model before giving up, letting long training-video
runs (many sequential Gemini calls) survive a mid-run rate limit instead of
losing chapters to placeholders.

## Scope

Applies to all four existing Gemini call sites: the flat path's
`generate_guide`, and the chaptered path's `detect_chapters`,
`generate_overview`, `generate_chapter_section`. Fallback triggers on any
Gemini call failure (not just 429s) — network errors, bad API key, 5xx, etc.
all get the same fallback attempt.

## Architecture

New helper:

```python
OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.1:8b")

class OllamaUnavailable(Exception):
    pass

def generate_with_ollama(prompt: str, model: str = OLLAMA_MODEL) -> str:
    ...
```

Implemented with stdlib `urllib.request` (no new dependency) posting
`{"model": model, "prompt": prompt, "stream": False}` with a 300s timeout
(chapter-slice prompts can be long). Returns `response["response"]` text on
success.

`OLLAMA_MODEL` is read from the environment at call time (same
`.env`/shell-override precedence already used for `GEMINI_API_KEY`), so a
user with a different model pulled can override without a code change.
Default is `llama3.1:8b`.

Each of the four call sites gets a fallback branch that runs after Gemini's
own retry policy is exhausted (or immediately, for the two paths that retry
zero times today):

- `generate_guide` (no retry today): on any exception, try Ollama once.
- `detect_chapters` (no retry today, raises `ChapterDetectionFailed`): try
  Ollama once before raising.
- `generate_overview` (1 retry today, `OVERVIEW_RETRY_ATTEMPTS = 2`): after
  retries exhausted, try Ollama once before the placeholder header.
- `generate_chapter_section` (3 retries today, `CHAPTER_RETRY_ATTEMPTS = 3`):
  after retries exhausted, try Ollama once before placeholder text.

Existing Gemini retry/backoff timing and attempt counts are unchanged.
Ollama is only ever attempted once, as the last step.

## Data Flow / Error Handling

`generate_with_ollama` raises `OllamaUnavailable` with a specific message for
each failure mode:

- Connection refused / unreachable (Ollama not running):
  `"Ollama isn't running — start it with `ollama serve`."`
- HTTP 404 (model not pulled):
  `"Ollama model '<model>' not found — pull it with `ollama pull <model>`."`

Each call site catches `OllamaUnavailable` and folds the reason into its
existing failure output:

- `generate_guide` / `detect_chapters`: raised error message includes both
  the original Gemini failure reason and the Ollama reason, e.g.
  `"Gemini request failed (<exc>) and <ollama reason>"`.
- `generate_overview` / `generate_chapter_section`: placeholder text is
  extended to also state the Ollama reason, so a user reading the guide
  understands why local fallback didn't save that section either.

If Ollama succeeds, its returned text is used exactly as a Gemini response
would be — no "generated via fallback" marker is added to guide output, so
output format is identical regardless of which backend produced it.

## Testing

Unit-tested only, consistent with the project's existing pattern of not
hitting real network/Gemini/Ollama in tests:

- `generate_with_ollama`: mock `urllib.request.urlopen` for a success
  response, a connection-refused error, and a 404 — verify text extraction
  and both `OllamaUnavailable` messages.
- Each of the 4 call sites: extend their existing Gemini-failure tests to
  also mock `generate_with_ollama`, covering both a successful fallback
  (Ollama text flows through as the result) and a failed fallback
  (augmented error/placeholder message appears).

No live end-to-end Ollama run is required before merge, matching how the
existing Gemini paths are verified (unit tests + one prior manual e2e run
against a real video).

## Out of Scope (YAGNI)

- Auto-installing or auto-starting Ollama; auto-pulling the model.
- A CLI flag for model choice (env var override only).
- Streaming responses from Ollama.
- Any "generated via fallback" annotation in guide output.
- Retrying the Ollama call itself on failure (single attempt only).

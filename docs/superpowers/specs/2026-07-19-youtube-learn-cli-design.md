# Design: `learn` — YouTube Tutorial to Step-by-Step Guide

**Date:** 2026-07-19
**Status:** Approved

## Purpose

Learn faster from YouTube coding/tech tutorials. Instead of watching a whole
video, run one command that fetches the video's transcript and produces a
clean, numbered step-by-step guide you can follow directly.

## Usage

```
python learn.py <youtube-url>
```

Output: a markdown guide saved to `guides/<video-title>.md`, path printed to
the console.

## Requirements

- Input: any common YouTube URL form (`watch?v=`, `youtu.be/`, `shorts/`).
- Output guide contains:
  - A short "What you'll build" intro
  - A "Prerequisites" list (tools, versions, accounts mentioned in the video)
  - Numbered action steps with exact commands and code snippets
- No timestamps in the guide (clean steps only).
- Free to run: uses the Google Gemini free tier.
- Primary content type: coding / tech tutorials.

## Architecture

A single Python CLI script plus a requirements file.

| File | Purpose |
|------|---------|
| `learn.py` | CLI entry point: URL parsing, transcript fetch, Gemini call, file output |
| `requirements.txt` | `youtube-transcript-api`, `google-genai` |
| `README.md` | Setup instructions incl. getting a free Gemini API key |
| `guides/` | Output directory, created on first run |
| `tests/test_url_parsing.py` | Unit tests for video-ID extraction |

Configuration: the Gemini API key is read from the `GEMINI_API_KEY`
environment variable. The model is `gemini-2.5-flash` (free tier, large
context window — handles hour-long transcripts).

## Data Flow

1. **Parse video ID** from the URL. Supported forms: `youtube.com/watch?v=ID`,
   `youtu.be/ID`, `youtube.com/shorts/ID`, with or without extra query
   parameters. Invalid input exits with a clear error.
2. **Fetch transcript** via `youtube-transcript-api`. Prefer a manual English
   transcript; fall back to auto-generated English captions; if neither
   exists, fall back to any available language (Gemini can translate).
3. **Generate guide** with one Gemini call. The prompt instructs the model to
   act on a coding tutorial transcript: extract numbered action steps, exact
   commands, code blocks, tool/version names; write the intro and
   prerequisites sections; omit filler and sponsor segments; output pure
   markdown.
4. **Save** to `guides/<sanitized-video-title>.md`. The title comes from
   YouTube's public oEmbed endpoint
   (`https://www.youtube.com/oembed?url=...`, no API key required); fall back
   to the video ID if that request fails. Print the saved path.

## Error Handling

| Failure | Behavior |
|---------|----------|
| URL not recognized as YouTube | Exit with "Could not find a YouTube video ID in that URL." |
| Video has no captions | Exit with "This video has no transcript available." |
| `GEMINI_API_KEY` missing | Exit with setup instructions (link to Google AI Studio). |
| Gemini auth error | Exit with "API key was rejected — check GEMINI_API_KEY." |
| Gemini rate limit (429) | Exit with "Free tier limit reached — try again in a minute." |
| Network failure | Exit with the underlying error message, non-zero exit code. |

All errors go to stderr with exit code 1; no stack traces for expected
failures.

## Testing

- **Unit tests** for `extract_video_id()` covering all supported URL forms
  and rejection of non-YouTube input (the only nontrivial pure logic).
- **Manual end-to-end check**: run against one real coding tutorial video and
  review guide quality before calling the project done.

## Out of Scope (YAGNI)

- Timestamps / links back to video moments (explicitly declined)
- Non-coding guide formats, summaries, quizzes
- Web UI, batch processing, playlist support
- Caching of transcripts or guides

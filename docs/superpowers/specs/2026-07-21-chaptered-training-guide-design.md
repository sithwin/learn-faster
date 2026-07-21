# Design: Chaptered Training Guide for Long Videos

**Date:** 2026-07-21
**Status:** Approved

## Purpose

`learn.py` currently sends a whole transcript to Gemini in one call and
produces one flat step-by-step guide. That works for short coding tutorials
but breaks down for multi-hour training videos (e.g. a 4-hour session): the
transcript is tens of thousands of words, a single-call output risks
truncation or thinning detail in later sections, and any failure means
redoing the whole thing. This feature adds an automatic chaptered pipeline
for long videos, producing one structured guide with a table of contents and
per-chapter sections, while leaving today's short-video behavior unchanged.

## Scope

Single video only (not playlists). Playlist support is out of scope for this
design.

## Architecture

`main()` gains a branch after transcript fetch: word count of the transcript
decides which pipeline runs.

- **Below ~3,000 words** (roughly a 15-20 minute tutorial): today's existing
  flat single-call path (`generate_guide`), unchanged.
- **At or above ~3,000 words**: the new chaptered pipeline, three phases:

  1. **Chapter detection** (one Gemini call) — the transcript, rendered with
     `[MM:SS]` timestamp markers per segment, is sent to Gemini asking for a
     JSON list of `{start_seconds, title}` marking major topic shifts.
     Target 5-15 chapters for a multi-hour video — the prompt explicitly
     asks for major sections, not one chapter per subtopic.
  2. **Overview generation** (one Gemini call) — produces the doc-level
     `# Title`, `## What you'll learn`, and a combined `## Prerequisites`
     section covering the whole video (the equivalent of today's guide's
     opening, scoped to all chapters instead of one flat set of steps).
  3. **Per-chapter generation** (one Gemini call per chapter) — each
     chapter's transcript slice (from its start time to the next chapter's
     start time, or end of transcript for the last one) is sent through a
     prompt that lets the model choose steps+code style or concept+key-points
     style depending on that chapter's actual content, returning
     `### Chapter N: <title>` markdown.

  Assembly concatenates: overview → table of contents (linking to each
  chapter heading) → all chapter sections, into one file at the same
  `guides/<title>.md` location used today.

## Data Flow / Transcript Handling

`fetch_transcript` changes from returning a flat string to returning the raw
list of `(start_seconds, text)` segments from the transcript API. Two helpers
sit on top:

- `flatten_transcript(segments) -> str` — joins segment text only (no
  timestamps), used by the short-video flat path so its behavior and
  existing tests are unaffected.
- `slice_transcript(segments, start, end) -> str` — joins segment text for
  all segments whose start falls within `[start, end)`, used to extract each
  chapter's transcript text for its generation call.

The chapter-detection prompt renders segments as `[MM:SS] text` lines so the
`start_seconds` values Gemini returns can be matched to real segment starts.
Matching a returned boundary to an actual slice point uses nearest-segment
matching (find the segment whose start is closest to the requested
boundary), not exact float equality, since Gemini's returned times are
approximate.

## Error Handling

- **Chapter-detection call fails, or its response isn't valid/parseable
  JSON:** the whole run falls back to today's flat single-call guide
  (`generate_guide`) instead of aborting. A note is printed to stderr (not
  treated as a fatal error) explaining the fallback.
- **Overview call fails:** retried once; if still failing, the document
  gets a minimal placeholder header (title only, no prerequisites section)
  and processing continues to chapter generation — losing the overview isn't
  worth discarding hours of chapter work.
- **A per-chapter call fails:** retried twice with backoff; if still failing,
  that chapter's section is replaced with:

  ```
  ### Chapter N: <title>
  *Could not generate this section (Gemini error: <short reason>). Re-run the tool to retry.*
  ```

  and the pipeline continues to the next chapter. Once chapter detection has
  succeeded (so the pipeline is committed to the chaptered path), the run
  always exits 0 and saves a file — the overview placeholder above covers
  the "overview also failed" case, so there is no scenario past that point
  where the whole run aborts. This is a deliberate departure from today's
  all-or-nothing `LearnError` behavior, since a partial multi-chapter guide
  is still valuable and a 4-hour video is expensive to reprocess from
  scratch.
- **Rate limiting across sequential calls:** a small fixed delay (1-2s)
  between per-chapter calls reduces the chance of hitting free-tier 429s
  across what can be 15+ back-to-back requests for a long video.

## Testing

**Unit-tested** (pure logic, no network or Gemini calls):
- `flatten_transcript` and `slice_transcript` — segment joining and boundary
  matching, including edge cases: a chapter starting mid-segment, the last
  chapter running to the end of the transcript, and a single-segment
  transcript.
- The word-count threshold decision (which pipeline a given transcript
  routes to).
- Parsing of the chapter-detection JSON response, including malformed or
  empty responses correctly triggering the flat-guide fallback.
- Placeholder text generation for a failed chapter.

**Not unit-tested** (network/Gemini-dependent, consistent with the existing
project's testing pattern for `fetch_transcript`/`generate_guide`): chapter
detection quality, per-chapter content quality, and retry/backoff timing.
Verified instead via one real end-to-end run against an actual long video.

## Out of Scope (YAGNI)

- Playlist processing (multiple videos as one course).
- A `--chapter N` flag to re-run a single failed chapter in isolation (the
  placeholder text tells the user to re-run the whole tool instead).
- Configurable chapter count or word-count threshold (both are constants for
  now; can become flags later if needed).
- YouTube's own chapter markers (description timestamps) as a chapter-boundary
  source — Gemini topic detection is used instead, per the approved approach.

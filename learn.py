"""learn.py — turn a YouTube coding tutorial into a step-by-step guide."""

import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import NamedTuple
from urllib.parse import parse_qs, urlparse

from google import genai
from google.genai import errors as genai_errors
from youtube_transcript_api import (
    CouldNotRetrieveTranscript,
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
    YouTubeTranscriptApi,
)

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
    except CouldNotRetrieveTranscript as exc:
        raise LearnError(f"Could not retrieve the transcript: {exc}")
    return " ".join(snippet.text for snippet in fetched)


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


def build_prompt(title: str, transcript: str) -> str:
    """Fill the guide prompt without str.format, which chokes on braces in transcripts."""
    return GUIDE_PROMPT.replace("{title}", title).replace("{transcript}", transcript)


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


def load_env(path: "Path | None" = None) -> None:
    """Load KEY=VALUE lines from a .env file into os.environ.

    Variables already set in the environment win, so a shell export still
    overrides the file. Blank lines, comments, and malformed lines are
    ignored. Defaults to the .env next to this script.
    """
    if path is None:
        path = Path(__file__).resolve().parent / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def main() -> None:
    load_env()
    if len(sys.argv) != 2:
        print("Usage: python learn.py <youtube-url>", file=sys.stderr)
        sys.exit(1)

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key or api_key == "your-key-here":
        print(
            "GEMINI_API_KEY is not set.\n"
            "Get a free key at https://aistudio.google.com/apikey then either:\n"
            "  - put it in the .env file next to learn.py:  GEMINI_API_KEY=your-key\n"
            '  - or set it in your shell:  $env:GEMINI_API_KEY = "your-key"  (PowerShell)\n'
            "                              export GEMINI_API_KEY=your-key   (bash/zsh)",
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
        out_dir = Path("guides")
        out_dir.mkdir(exist_ok=True)
        out_path = out_dir / f"{sanitize_filename(title)}.md"
        out_path.write_text(guide, encoding="utf-8")
    except (ValueError, LearnError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    except OSError as exc:
        print(f"Could not write guide: {exc}", file=sys.stderr)
        sys.exit(1)

    print(f"Guide saved to {out_path}")


if __name__ == "__main__":
    main()

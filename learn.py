"""learn.py — turn a YouTube coding tutorial into a step-by-step guide."""

import json
import re
import urllib.parse
import urllib.request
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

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

3. Put the key in the `.env` file next to `learn.py` (easiest — set it once):

   ```
   GEMINI_API_KEY=your-key
   ```

   The `.env` file is git-ignored, so your key never gets committed.

   Alternatively, set it in your shell (a shell variable overrides `.env`):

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

- **"This video has no transcript available."** — the video has captions
  disabled; try another video.
- **"Free tier limit reached"** — the Gemini free tier allows a limited
  number of requests per minute/day; wait and retry.
- **"API key was rejected"** — re-check the key in `.env` (or, if set in the
  shell, check it: `echo $env:GEMINI_API_KEY` in PowerShell — the shell value
  overrides `.env`).

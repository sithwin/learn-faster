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

## Troubleshooting

- **"This video has no transcript available."** — the video has captions
  disabled; try another video.
- **"Free tier limit reached"** — the Gemini free tier allows a limited
  number of requests per minute/day; wait and retry.
- **"API key was rejected"** — re-check the key in `.env` (or, if set in the
  shell, check it: `echo $env:GEMINI_API_KEY` in PowerShell — the shell value
  overrides `.env`).

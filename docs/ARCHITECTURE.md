# Architecture

CatLapse follows a small SOLID-oriented boundary layout:

- `CatLapse` coordinates UI state and user actions.
- `capture_frame` is the capture boundary and refuses empty or unavailable sources.
- `ffmpeg_candidates` isolates executable discovery without changing PATH.
- Session folders are immutable recovery units; each frame is written to a temporary file and renamed only after success.
- Tests exercise timing math, atomic frame completion, and metadata round-tripping without recording personal apps.

The next natural extraction is a dedicated Windows Graphics Capture adapter for environments where FFmpeg's `gdigrab` cannot capture a protected window.

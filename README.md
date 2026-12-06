# CatLapse

CatLapse is a small Windows study-timelapse recorder with a cat-themed interface.

![CatLapse UI](docs/catlapse-ui.png)

## Highlights

- Captures a selected window or a specific monitor; never falls back to the whole desktop.
- Safe timestamped sessions with numbered JPG frames and atomic temp-file saves.
- Pause/resume, recovery from existing sessions, disk-space checks, and MP4 export through FFmpeg.
- Separate capture interval and playback FPS controls; defaults to 10 seconds / 24 fps.
- Optional Current Task focus card with large adaptive text, subnotes, timer, and local autosave.
- Blue paper-style cat theme, transparent multi-size icon, no audio, streaming, or cloud upload.

## Run locally

Requires Windows, Python 3.11+, Pillow, and FFmpeg for preview/capture/export.

```powershell
python -m pip install pillow pytest
python catlapse.pyw
python -m pytest -q
```

The Desktop shortcut created for the local install targets `outputs/CatLapse/CatLapse.pyw` through `pythonw.exe`.

## Design notes

The UI owns presentation and state; capture, session persistence, and FFmpeg discovery are kept as replaceable service boundaries. This keeps the safety rules testable and makes a future Windows Graphics Capture backend possible without changing the timing/session UI.

## Limitations

Protected windows may reject capture. FFmpeg must be installed locally; CatLapse reports when it cannot find it and preserves raw JPG frames so export can be retried later.

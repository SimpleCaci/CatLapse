import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw
from catlapse import ffmpeg_candidates

ROOT = Path(__file__).resolve().parent

def test_estimate_math():
    assert round(3600 / 10 / 24, 2) == 15.0

def test_atomic_frame_and_export():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        for i in range(1, 4):
            tmp = p / f".frame_{i:06d}.tmp.jpg"
            Image.new("RGB", (320, 180), (30 + i * 20, 30, 30)).save(tmp, quality=85)
            tmp.replace(p / f"frame_{i:06d}.jpg")
        assert len(list(p.glob("frame_*.jpg"))) == 3
        ff = shutil.which("ffmpeg") or next(ffmpeg_candidates(), None)
        if ff:
            out = p / "timelapse.mp4"
            r = subprocess.run([ff, "-y", "-framerate", "1", "-i", str(p / "frame_%06d.jpg"), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], capture_output=True)
            assert r.returncode == 0 and out.exists()

def test_mp4_is_probeable(tmp_path):
    ff = next(ffmpeg_candidates(), None)
    if not ff:
        return
    for i in range(1, 4):
        Image.new("RGB", (320, 180), (20, 40 + i * 20, 80)).save(tmp_path / f"frame_{i:06d}.jpg", quality=85)
    out = tmp_path / "timelapse.mp4"
    result = subprocess.run([str(ff), "-y", "-framerate", "1", "-i", str(tmp_path / "frame_%06d.jpg"), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], capture_output=True)
    assert result.returncode == 0 and out.exists() and out.stat().st_size > 0
    probe = ff.with_name("ffprobe.exe")
    if probe.exists():
        checked = subprocess.run([str(probe), "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(out)], capture_output=True, text=True)
        assert checked.returncode == 0 and float(checked.stdout.strip()) > 0

def test_session_metadata_round_trip(tmp_path):
    meta = {"kind": "monitor", "interval": 10, "fps": 24}
    (tmp_path / "session.json").write_text(json.dumps(meta))
    assert json.loads((tmp_path / "session.json").read_text())["fps"] == 24

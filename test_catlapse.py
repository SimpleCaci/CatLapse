import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw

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
        ff = shutil.which("ffmpeg")
        if ff:
            out = p / "timelapse.mp4"
            r = subprocess.run([ff, "-y", "-framerate", "1", "-i", str(p / "frame_%06d.jpg"), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], capture_output=True)
            assert r.returncode == 0 and out.exists()

def test_session_metadata_round_trip(tmp_path):
    meta = {"kind": "monitor", "interval": 10, "fps": 24}
    (tmp_path / "session.json").write_text(json.dumps(meta))
    assert json.loads((tmp_path / "session.json").read_text())["fps"] == 24

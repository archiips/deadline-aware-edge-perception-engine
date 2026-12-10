"""Generate browser fixtures from the archived paired replay and pinned video."""
import csv
import io
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile

from benchmark import sha256

root = Path(__file__).resolve().parents[1]
video = root / ".local/assets/rush-hour.webm"
output = root / "demo/replay"
config = json.loads((root / "benchmarks/workloads.json").read_text())
if sha256(video) != config["video_sha256"]:
    raise ValueError("Unexpected replay video")
data = {}
with ZipFile(root / "docs/benchmarks/mac-cpu-capture.zip") as zip_file:
    for policy in ("fifo", "deadline"):
        raw = zip_file.read(f"mac-cpu-capture/above-1-{policy}.csv").decode()
        rows = list(csv.DictReader(io.StringIO(raw)))
        if [int(row["frame_id"]) for row in rows] != list(range(84)):
            raise ValueError("Frame IDs do not match the footage")
        data[policy] = [
            {key.removesuffix("_ms"): float(row[key]) if row[key] else None
             for key in ("release_ms", "admission_ms", "dispatch_ms", "terminal_ms", "deadline_ms")}
            | {"outcome": row["outcome"], "detections": int(row["detections"]) if row["detections"] else None}
            for row in rows
        ]
if [r["release"] for r in data["fifo"]] != [r["release"] for r in data["deadline"]]:
    raise ValueError("The release clocks differ")
(output / "capture.json").write_text(json.dumps(data, separators=(",", ":")) + "\n")
subprocess.run(
    ["ffmpeg", "-y", "-v", "error", "-i", video, "-vf", "trim=end_frame=84,scale=256:144,tile=12x7",
     "-frames:v", "1", "-q:v", "3", output / "frames.jpg"],
    check=True,
)

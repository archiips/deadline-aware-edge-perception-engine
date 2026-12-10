"""Verify the user-facing command against the native CPU runtime."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

script, engine, sample = map(Path, sys.argv[1:])
with tempfile.TemporaryDirectory(prefix="perception review ") as folder:
    directory = Path(folder)
    video = directory / "Clip <test>.webm"
    video.symlink_to(sample.resolve())
    output = directory / "my report"
    cmd = [sys.executable, script, video, "--engine", engine, "--fps", "10", "--deadline-ms", "80",
           "--frames", "8", "--output", output]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    report = json.loads((output / "report.json").read_text())
    assert report["settings"]["frames"] == 8
    assert report["settings"]["fps"] == 10
    assert report["settings"]["deadline_ms"] == 80
    page = (output / "report.html").read_text()
    # The command reports the resolved source filename, even when invoked through a symlink.
    assert report["video"] == sample.resolve().name
    assert set(report["policies"]) == {"fifo", "latest", "deadline"}
    for policy, stats in report["policies"].items():
        assert stats["offered"] == sum(stats["counts"].values()) == 8
        assert (output / f"{policy}.csv").is_file()
        assert f"href='{policy}.csv'" in page
    repeated = subprocess.run(cmd, capture_output=True, text=True)
    assert repeated.returncode and (output / "report.html").read_text() == page
    bad = subprocess.run([sys.executable, script, directory / "missing.mp4"],
                         capture_output=True, text=True)
    assert bad.returncode and "Expected a local video file" in bad.stderr

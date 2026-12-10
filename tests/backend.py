"""Verify provider selection and CPU execution profiling through the native CLI."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

exe, model, video = sys.argv[1:]
unsupported = subprocess.run([exe, "--backend", "unknown", model, video, "1"],
                             capture_output=True, text=True)
assert unsupported.returncode and "BACKEND" in unsupported.stderr, unsupported.stderr
with tempfile.TemporaryDirectory() as folder:
    result = subprocess.run([exe, "--backend", "cpu", "--ort-profile", str(Path(folder) / "cpu"),
                             model, video, "1"], capture_output=True, text=True, check=True)
    profile = next(Path(folder).glob("cpu*.json"))
    providers = {event.get("args", {}).get("provider") for event in json.loads(profile.read_text())
                 if event.get("cat") == "Node"}
    assert "CPUExecutionProvider" in providers
    assert "CUDAExecutionProvider" not in providers
    assert "frame,0," in result.stdout

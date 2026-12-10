#!/usr/bin/env python3
"""Run the three-policy comparison on an Ubuntu ARM64 device over SSH."""

import argparse
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from run_perception import add_run_arguments


def run(args):
    if not re.fullmatch(r"(?:[\w][\w.-]*@)?[\w][\w.-]*", args.host, re.ASCII):
        raise ValueError("use an SSH alias, hostname, or user@hostname")
    if not args.video.is_file():
        raise ValueError(f"video is not a file: {args.video}")
    output = args.output.absolute()
    if output.exists() or output.is_symlink():
        raise ValueError(f"output already exists: {output}")
    config = ["-F", str(args.ssh_config)] if args.ssh_config else []
    remote_run = f".cache/deadline-perception/runs/{uuid4().hex}"
    remote_video = f"{remote_run}/clip"
    runner = f"{args.remote_repo.rstrip('/')}/run_perception.py"
    engine = f"{args.remote_repo.rstrip('/')}/build/edge_perception"

    def ssh(*command):
        subprocess.run(["ssh", *config, args.host, shlex.join(command)], check=True)

    def scp(*operands):
        subprocess.run(["scp", *config, *operands], check=True)

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".perception-", dir=output.parent) as staging:
        staged_report = Path(staging) / "report"
        ssh("test", "-x", engine)
        ssh("test", "-f", runner)
        ssh("mkdir", "-p", remote_run)
        print(f"Remote run: {args.host}:{remote_run}", flush=True)
        scp(str(args.video.absolute()), f"{args.host}:{remote_video}")
        ssh("python3", runner, remote_video, "--output", f"{remote_run}/report",
            "--fps", str(args.fps), "--deadline-ms", str(args.deadline_ms),
            "--capacity", str(args.capacity), "--frames", str(args.frames))
        scp("-r", f"{args.host}:{remote_run}/report", str(staged_report))
        for filename in ("report.json", "report.html"):
            if not (staged_report / filename).is_file():
                raise ValueError(f"device report is missing {filename}")
        if output.exists() or output.is_symlink():
            raise ValueError(f"output already exists: {output}")
        staged_report.rename(output)
    print(f"Local report: {(output / 'report.html').as_uri()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", help="SSH alias, hostname, or user@hostname")
    parser.add_argument("video", type=Path, help="Local recorded video")
    parser.add_argument("--output", type=Path, required=True, help="New local report directory")
    parser.add_argument("--remote-repo", default="deadline-aware-edge-perception-engine",
                        help="Device checkout path, absolute or relative to its SSH home")
    parser.add_argument("--ssh-config", type=Path, help="Use this OpenSSH configuration file")
    add_run_arguments(parser)
    try:
        run(parser.parse_args())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"on-device: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

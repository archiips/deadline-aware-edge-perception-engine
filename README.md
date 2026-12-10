# Deadline-Aware Edge Perception Engine

A C++20 edge-perception runtime for recorded video. Run your own clip through the built-in NanoDet detector, set an FPS and a deadline, and compare three frame schedulers in a local report. The engine uses FFmpeg for decoding and ONNX Runtime for inference.

[Quickstart](#quickstart) · [Interactive replay](https://deadline-aware-perception-replay.vercel.app/) · [Project report](docs/project-report.md) · [Architecture](PROJECT_DETAILS.md#architecture)

## Release scope

- **Local workflow.** Run all three policies in one command on Apple Silicon and get HTML and JSON reports, per-frame CSV traces, and logs. Verified from a clean clone with a separate MP4.
- **Remote workflow.** Upload a recorded clip over SSH, run CPU inference on Ubuntu 24.04 ARM64, and retrieve the same report. Verified end to end on an ARM64 Linux container.
- **Reproducible experiments.** Compare schedulers across six workloads on Apple M3 and compare CPU and CUDA on the same Colab T4 VM. Published captures include raw traces and test conditions.

**Future work.** Validate the recorded-clip workflow on a physical Raspberry Pi 5, then add live camera capture. The current release measures observed soft deadlines on recorded input.

| Scheduler | Behavior under load |
| --- | --- |
| FIFO | Processes queued frames oldest first and rejects new arrivals when the queue is full. |
| Latest-frame-first | Favors the newest buffered frame and drops older frames it supersedes. |
| Deadline-aware | Uses a calibrated service estimate to skip frames unlikely to finish on time. |

## Replay the overload

[![FIFO and deadline-aware replay panels show queue depth and on-time, late, dropped, and source-missed frames.](docs/demo/overload-poster.png)](docs/demo/fifo-vs-deadline.mp4)

[Open the interactive replay](https://deadline-aware-perception-replay.vercel.app/) to play, scrub, and inspect individual frames. The [17-second video](docs/demo/fifo-vs-deadline.mp4) shows the same two measured Mac runs against a shared, slowed clock. Both offer 84 traffic frames at 92 FPS with a 70 ms deadline and four waiting slots.

## What changes under load

![Median on-time results per second across below-capacity, near-capacity and overload runs. Whiskers show the range of three Mac CPU trials.](docs/benchmarks/steady-throughput.png)

**On-time results per second** counts frames completed by their deadline over the scheduled offering window. Every frame is also accounted for as on time, late, dropped by the scheduler, or missed by the source. The [Mac CPU report](docs/benchmarks/mac-cpu.md) includes the burst and recovery trace, deadline and queue sensitivity, test conditions, and raw capture.

## Quickstart

On Apple Silicon, install the build prerequisites if needed with `brew install cmake ffmpeg`. Use Python 3.11 or newer. From the repository root:

```sh
bash scripts/setup-local.sh
python3 run_perception.py "/path/to/your video.mp4" --fps 30 --deadline-ms 70
```

The first run downloads and verifies the built-in NanoDet weights. Open the printed report URL in your browser. The report and three raw traces are saved to a new directory under `build/reports/`. By default the command evaluates up to 300 frames per policy. Use `--frames`, `--capacity`, or `--output` to change the limit, waiting slots, or destination. Every policy runs once. The input video stays on your machine.

See the [local video plan](docs/local-video-plan.md) for implementation details.

## Run a recorded clip over SSH

The recorded-video workflow targets Ubuntu 24.04 ARM64 with CPU inference.
Set up SSH access and verify the device's host key. On the device, install the
dependencies and build from the same repository revision as your workstation.

```bash
sudo apt-get update
sudo apt-get install -y build-essential cmake curl ca-certificates python3 \
  libavformat-dev libavcodec-dev libavutil-dev libswscale-dev
bash scripts/setup-local.sh
```

From your workstation, replace `robot` with your SSH alias or `user@hostname`.
The target needs network access to fetch the detector on its first run.

```bash
python3 run_on_device.py robot "/path/to/my clip.mp4" \
  --remote-repo deadline-aware-edge-perception-engine \
  --fps 30 --deadline-ms 100 --frames 300 --output build/reports/robot-run
```

Open `build/reports/robot-run/report.html` locally. The output also contains
the JSON report, frame traces, and logs. The uploaded clip and generated report
remain under the SSH user's `.cache/deadline-perception/runs/` directory. Each
run prints its exact path so you can recover the report or remove the files
afterward. See the [on-device plan](docs/on-device-plan.md).

### Run one policy directly

Follow the [Apple Silicon setup](docs/setup.md) to build the CLI and verify the pinned model, video and runtime downloads. Then run a 60-frame paced replay:

```sh
build/edge_perception --paced deadline \
  .local/assets/nanodet.onnx .local/assets/rush-hour.webm \
  60 60 4 70 25 --warmup 8 > build/deadline.csv
```

The positional settings are FPS, frame limit, queue capacity, deadline in milliseconds, and estimated service time in milliseconds. Swap `deadline` for `fifo` or `latest` to change the policy. Paced mode emits one terminal CSV row per offered frame and writes resource peaks to stderr. Use the [serial example](docs/setup.md) to export individual detection boxes.

## Run the benchmark

```sh
ctest --test-dir build --output-on-failure
python3 benchmarks/benchmark.py run \
  --executable build/edge_perception \
  --model .local/assets/nanodet.onnx \
  --video .local/assets/rush-hour.webm \
  --output build/benchmark-run
```

Choose a new output directory for each capture. The runner calibrates the arrival rates on the current host, rotates execution order, and validates each trial against the offered schedule. To regenerate the metrics from existing raw traces, run `python3 benchmarks/benchmark.py reduce build/benchmark-run`.

On the same Colab T4 VM, switching from CPU to CUDA reduced median per-frame processing from **40.71 ms to 8.17 ms**. See the [paired report and raw capture](docs/benchmarks/colab-t4.md) for placement, parity, and total pipeline timing. These experiments measure observed soft deadlines on recorded workloads.

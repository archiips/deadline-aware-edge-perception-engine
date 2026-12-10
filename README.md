# Deadline-Aware Edge Perception Engine

A C++20 runtime for testing how camera perception behaves when frames arrive faster than inference can finish. It decodes a local traffic clip with FFmpeg, runs NanoDet with ONNX Runtime, and compares three policies on the same replay schedule.

[Quickstart](#quickstart) · [Mac CPU benchmark](docs/benchmarks/mac-cpu.md) · [Architecture](PROJECT_DETAILS.md#architecture) · [Project plan](PROJECT_PLAN.md)

| Scheduler | Behavior under load |
| --- | --- |
| FIFO | Processes queued frames oldest first and rejects new arrivals when the queue is full. |
| Latest-frame-first | Favors the newest buffered frame and drops older frames it supersedes. |
| Deadline-aware | Uses a calibrated service estimate to skip frames unlikely to finish on time. |

## What changes under load

![Median on-time results per second across below-capacity, near-capacity and overload runs. Whiskers show the range of three Mac CPU trials.](docs/benchmarks/steady-throughput.png)

**On-time results per second** counts frames completed by their deadline over the scheduled offering window. Every frame is also accounted for as on time, late, dropped by the scheduler, or missed by the source. The [Mac CPU report](docs/benchmarks/mac-cpu.md) includes the burst and recovery trace, deadline and queue sensitivity, test conditions, and raw capture.

## Quickstart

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

The current release covers CPU replay and scheduler benchmarking on a Mac. Colab CUDA and a paired CPU/GPU comparison are the next milestone. The project measures observed soft deadlines on recorded workloads.

# Mac CPU scheduler benchmark

December 10, 2026 · Apple M3 · macOS 26.2 · ONNX Runtime 1.23.2 CPU · NanoDet FP32

**At 92 FPS offered, deadline-aware scheduling produced 58.0 on-time results/s versus 55.9 for latest-frame-first. Latest-frame-first delivered substantially lower tail latency, with a median trial p99 of 31.4 ms versus 66.8 ms.** The result is specific to this clip, machine and workload.

## Results

Rates are medians across three trials. Brackets show the observed minimum and maximum. The three p99 values are medians of per-trial completed-frame p99s in FIFO / latest / deadline order. Lower p99 is better for completed frames, while the on-time rate also reflects dropped work.

| Offered workload | FIFO on time/s | Latest on time/s | Deadline on time/s | p99 (ms) |
| --- | ---: | ---: | ---: | --- |
| 33 FPS · below capacity | 33.0 | 33.0 | 33.0 | 24.5 / 24.7 / 24.4 |
| 56 FPS · near capacity | 56.0 | 55.3 | 56.0 [55.3–56.0] | 50.3 / 38.8 / 49.4 |
| 92 FPS · above capacity | 7.7 [7.7–8.8] | 55.9 | 58.0 [57.0–58.0] | 95.6 / 31.4 / 66.8 |
| 33 → 92 → 33 FPS · burst | 28.7 | 37.9 | 38.5 [38.5–39.0] | 92.9 / 33.8 / 68.4 |
| 92 FPS · 45 ms deadline | 4.4 | 55.9 [52.6–55.9] | 55.9 | 92.6 / 32.7 / 44.1 |
| 92 FPS · one waiting slot | 55.9 | 55.9 | 55.9 | 38.6 / 30.4 / 31.8 |

- **Overload.** Across the three 92 FPS trials per policy, FIFO completed 132 frames late. Latest completed 153 on time and deadline-aware completed 158 on time. Both alternatives had zero late completions in these three trials.
- **Burst recovery.** In the recovery segment, latest delivered all 72 results on time across three trials, deadline-aware delivered 70, and FIFO delivered 66. FIFO had a 385 ms maximum gap between on-time results during the full burst trial. The corresponding largest gaps across runs were 35 ms for latest and 34 ms for deadline-aware.
- **Sensitivity.** A one-slot queue made the three median rates equal in this capture. With four slots and a 45 ms deadline, latest and deadline-aware tied on median on-time rate and deadline-aware had the narrower observed spread.
- **Source and memory.** The reducer reconciled all 4,536 scheduled frames across 54 trials. Eleven missed admission at the source, nine in FIFO's 92 FPS comparison and two in latest's tight-deadline comparison. Those counts can reflect host and decoder timing. Reported peak process RSS ranged from 73.8 to 87.1 MiB across trials.

![Waiting queue depth through the burst and recovery for all three schedulers in repeat two. The shaded interval marks the 92 FPS burst.](burst-queue.png)

## How it was measured

- Replay used the first 84 frames of the pinned traffic clip. Each fresh process warmed up on eight frames before restarting at frame zero. Burst trials used 24 frames below capacity, 36 at overload, and 24 in recovery. The standard deadline was 70 ms with four waiting slots.
- After eight warm-up frames were discarded, the serial calibration measured 72 frames. Median decode was 3.51 ms. Median processing was 18.01 ms and p90 was 18.14 ms, yielding a nominal service rate of 55.5 FPS and a fixed 19 ms estimate. Paced trials include CPU contention between decode and inference.
- On-time rate divides on-time completions by scheduled offering time, including the last offer interval and excluding drain time. Completed-frame latency runs from scheduled release to result readiness and uses nearest-rank percentiles. Timing excludes CSV writing. The reported on-time publication gap measures intervals between adjacent on-time results. RSS includes warm-up and decoder/runtime memory.
- The runner rotated policy order in each workload. This is one short clip, one host, and three repeats per comparison. The difference between the two freshness-oriented policies is modest and depends on deadline and queue size. No hardware deadline guarantees follow from these runs.

## Reproduce the capture analysis

The [raw capture](mac-cpu-capture.zip) contains the run manifest, calibration CSV, all 54 traces and resource logs, and the machine-readable summary. It contains benchmark output only. The source revision in the capture identifies the benchmark binary and runner before the documentation commit. Apple M3 and macOS 26.2 were verified separately because the sandbox limited host discovery during the run.

From the project root, extract and re-reduce:

```sh
unzip -q docs/benchmarks/mac-cpu-capture.zip -d build/archived-benchmark
python3 benchmarks/benchmark.py reduce build/archived-benchmark/mac-cpu-capture
```

To regenerate the charts, install Matplotlib 3.10.8 in a separate Python environment and run:

```sh
python3 benchmarks/plot.py build/archived-benchmark/mac-cpu-capture docs/benchmarks
```

To collect a fresh run, use the [README benchmark command](../../README.md#run-the-benchmark). Load levels are recalibrated to the host. The exact original settings remain available in the archived manifest.

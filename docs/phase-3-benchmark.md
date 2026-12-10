# Phase 3 benchmark protocol

## Spec and review before building

Use the existing Mac CPU binary and the pinned NanoDet and traffic assets. Benchmark all three schedulers on identical release schedules. The report should answer which outcomes change with load, how much measurements vary across repeats, and where policy ordering changes. Leave CUDA and public pushing for later.

- Calibrate serial processing with eight warm-up frames, then use p50 processing time to estimate a nominal service rate and round p90 upward for the fixed deadline-aware estimate. Each paced trial starts a fresh process and warms the same model on eight frames before replaying from frame zero.
- Start with below, near and above nominal capacity. Include a low/high/low burst with a timestamp-contiguous change in release rate. Vary the deadline and queue capacity in separate overload cases. Rotate execution order over three repeats.
- Trace every offered frame and every terminal outcome. Reject incomplete trials and inconsistent accounting before computing metrics. Keep failed trials in the manifest. Use scheduled offering duration for on-time results per second and only completed frames for latency percentiles. Peak RSS is for the whole process, including warm-up, runtime and decoding.
- Keep the existing serial and paced commands compatible. Extend paced replay with explicit warm-up and burst options. Capture process resource data alongside the existing trace. Use a standard-library Python runner and reducer. Retain raw CSVs and manifests outside Git by default. Publish compact measured summaries and charts with a reproducible command.

The review changed two details. Treat nominal capacity as an estimate because producer throughput and contention can change delivered load. Report source misses separately and flag them as a comparison limitation. Record the final scheduled interval explicitly in the reducer so a burst or drain cannot distort the throughput denominator.

## Build checkpoints

1. Test the mixed-rate schedule and preserve the existing CLI. Add warm-up, burst configuration and resource measurement.
2. Test the reducer using exact synthetic rows, including swapped frame IDs and misclassified deadlines. Add versioned workloads, trial orchestration, provenance and offline re-analysis.
3. Run the complete benchmark and independently reconcile its CSVs. Review the diff, report the observed spread and provide two README charts. Commit each coherent checkpoint locally.

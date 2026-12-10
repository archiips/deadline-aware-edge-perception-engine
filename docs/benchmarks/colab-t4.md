# Colab T4 · paired CPU and CUDA benchmark

December 10, 2026 · One Colab Linux x86-64 VM · Tesla T4, 15 GiB, NVIDIA driver 580.82.07

The CUDA backend reduced median per-frame processing from **40.71 ms to 8.17 ms**. Including video decode, the median fell from **48.77 ms to 16.01 ms**. Those are **4.98×** and **3.05×** speedups respectively on this workload.

| Serial measurement | CPU | CUDA |
| --- | ---: | ---: |
| Processing p50 | 40.71 ms | 8.17 ms |
| Processing p95 | 54.38 ms | 10.55 ms |
| Decode and processing p50 | 48.77 ms | 16.01 ms |
| Decode and processing p95 | 64.86 ms | 29.91 ms |

Rows are medians of three per-run percentiles. Each run sampled 72 frames after discarding the first eight. Processing includes preprocessing, synchronous inference with any transfers, and postprocessing. Both providers used the same binary, ONNX Runtime 1.23.2, FP32 NanoDet and frame sequence. CUDA TF32 was disabled. Profiling ran separately from timing.

## Paced replay

Median on-time results per second at a 70 ms deadline with four waiting slots:

| Offered load | Scheduler | CPU | CUDA |
| --- | --- | ---: | ---: |
| 21 FPS | FIFO | 1.75 | 21.00 |
| 21 FPS | Latest-frame-first | 13.65 | 21.00 |
| 21 FPS | Deadline-aware | 18.20 | 21.00 |
| 33 FPS | FIFO | 0.55 | 33.00 |
| 33 FPS | Latest-frame-first | 2.20 | 33.00 |
| 33 FPS | Deadline-aware | 14.30 | 33.00 |

The 21 and 33 FPS rates are anchored to the measured CPU median, so both are within the tested CUDA backend's capacity. Each cell summarizes three runs of 60 frames. CUDA completed **1,080 of 1,080** offered frames on time. The CPU had 50 source misses at 33 FPS across its nine runs. Its paced results include decode contention and deadline behavior on this VM. The serial comparison isolates the provider switch more directly.

The frozen estimates were 46 ms on CPU and 10 ms on CUDA. The estimates affect deadline-aware dispatch only. FIFO and latest-first used identical policy settings across backends.

## Evidence and reproduction

- **Placement.** The 12-frame CPU profile contained 2,100 CPU-provider node events. The CUDA profile contained 2,700 CUDA-provider node events, including 876 convolution events, with zero CPU-provider node events in that sample. The provider graphs have different fusions, so event counts are evidence of placement.
- **Output parity.** All 50 detections matched by frame and class. Minimum matched box IoU was 0.999995 and maximum confidence difference was about 0.000001.
- **Accounting.** All 36 paced traces reconciled by frame ID. A separate local review recalculated the serial medians and checked every recorded completion against its deadline.
- **Checks.** 22/22 local CTest checks passed. In Colab, 21/21 CTest checks passed after updating the portable pacing fixture. The capture build predates the additional local comparison-validator test. The first Colab suite exposed that a 120 FPS smoke test could miss every source slot on that host. The revised test verifies completion at a lower rate and separately verifies accounting at 120 FPS.

[Raw Colab capture](colab-t4-capture.zip) · [Colab setup and commands](../phase-4-colab.md#reproduce-in-colab)

The capture includes the VM fingerprint, driver, library and asset identities, provider profiles, and raw traces. Both providers ran on the same VM. These results are scoped to this resource allocation and clip. They do not compare the T4 against the separate Mac benchmark or establish physical edge deployment performance.

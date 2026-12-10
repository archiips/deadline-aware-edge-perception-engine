# Phase 4 · Same-runtime Colab CUDA comparison

## Spec and pre-build review

Run the same Linux x86-64 C++ binary with ONNX Runtime CPU and CUDA execution providers on one Colab GPU VM. Keep the pinned detector, video, FP32 settings, CPU intra-op thread count, input resolution and postprocessing constant. Disable TF32 in the CUDA provider. Leave batching, explicit streams and precision experiments for later.

1. Extend the CLI with explicit backend selection and optional ONNX Runtime profiling. Keep CPU as the default and fail clearly if the selected CUDA provider cannot initialize.
2. Build against the official GPU C++ distribution. Verify driver and linked library compatibility. Prove provider placement with a short profiled run and count CPU fallback nodes. Compare output detections by frame and class using box IoU and score tolerance. Keep profile instrumentation out of timed runs.
3. Alternate CPU/CUDA order for three serial pairs. Discard the first eight timed frames in each process. Compare per-frame processing and total pipeline time on the same input frames. Use two paced FPS settings anchored to the Colab CPU calibration and run all three schedulers on both backends. Keep the replay deadline, capacity and schedule fixed within each pair, and record each backend's calibrated service estimate.
4. Export traces, summaries and host details before releasing the runtime. Review same-host evidence and full frame accounting. Treat missing GPU access, failed placement or failed parity as an incomplete comparison.

**Review refinement.** The main speed comparison uses unprofiled serial runs to avoid confusing different scheduler decisions with model acceleration. Paced runs show deadline behavior separately. Transfer time, preprocessing and postprocessing remain included in the processing interval. Box-output parity on a sample is a functional check and does not establish model accuracy.

## Reproduce in Colab

Open a Python notebook with a **T4 GPU** runtime and place a checkout or source archive of the desired revision in the VM. The same steps work inside an already authenticated Colab CLI session. Run the setup and measurement commands from the project root in one VM:

```bash
bash notebooks/setup-colab.sh
source .local/colab-env.sh
python3 benchmarks/compare_backends.py \
  --executable build/edge_perception \
  --model .local/assets/nanodet.onnx \
  --video .local/assets/rush-hour.webm \
  --output build/colab-comparison
```

The setup checks the model, video and native runtime hashes. If Colab already has the fixtures from a previous validated upload at the same paths, setup verifies those files and reuses them. It records the resolved CUDA libraries at `.local/colab-provider-libraries.txt`. Include that file in the export. If setup installed compatibility wheels, also save `python3 -m pip list --path .local/deps/cuda12 --format=freeze`.

CPU and CUDA are exercised with the same executable and ONNX Runtime release on the attached VM. The comparison checks GPU convolution in the profiled run. Detection matching uses frame and class, at least 0.95 box IoU, and at most 0.01 confidence difference. At least 98% of the larger detection set must match. The capture contains the raw profiles and serial and paced traces. Export the whole result directory before disconnecting. A failed or interrupted run can be inspected through its partial summary and logs.

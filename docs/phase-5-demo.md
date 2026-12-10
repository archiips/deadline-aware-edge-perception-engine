# Phase 5 · Release review and overload demo

Use one paired workload from the archived Mac CPU benchmark. Present its shared source footage, then play back the two independent scheduler traces against the same expanded scheduled clock. Show queue occupancy, outcome counts and the age of each latest completion. End with reconciled counts and link the full repeated experiment. The video is a trace replay with observed engine output, and uses no fabricated boxes or timing. Keep the existing Colab benchmark link and separate Mac setup from the README's primary navigation.

## Build and review

1. Render a short H.264 video and poster from the pinned clip and the archived 92 FPS repeat. Keep scene labels, source-frame identity and the 70 ms budget legible. Use the same workload in both panels and count source misses separately.
2. Inspect the source, overload and result moments visually. Check playback with FFmpeg, validate the displayed IDs and totals against the original CSV, and document how to rebuild.
3. Rebuild and rerun the CPU verification from a clean configure, check links and the final diff, and keep the release changes local for review.

**Review revision.** Show the two schedulers as separately recorded trials rather than sharing a fabricated moment or service time. Slow the trace clock and label it explicitly. Use a tracked MP4 link and inline poster so the explanation remains accessible where Markdown cannot play video inline.


## Rebuild the demo

Install Pillow 13.0.0 in a Python environment and use the FFmpeg build from the setup guide.

```sh
python3 benchmarks/render_demo.py docs/benchmarks/mac-cpu-capture.zip \
  .local/assets/rush-hour.webm docs/demo
```

The source is the first archived 92 FPS repeat, where both trials had zero source misses. FIFO completed 7 frames on time, returned 46 late and dropped 31. Deadline-aware completed 52 on time, returned none late and dropped 32. Both total 84 offered frames. The three-repeat comparison lives in the [Mac CPU report](benchmarks/mac-cpu.md). Traffic footage is by Taurus Media Technik and is available under CC0. [Clip provenance](setup.md#asset-provenance)

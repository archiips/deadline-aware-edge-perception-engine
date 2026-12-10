# Local interactive replay

Build a static, local-only viewer for the paired 92 FPS capture in the Phase 3 archive. Both lanes use the same release clock and show independent recorded outcomes. Keep the Fleet walkthrough's guided comparison and visual cause-and-effect. Use the actual camera frames as the main visual. A 3D model would duplicate information the footage and queue already convey.

The viewer has an explicit play/pause control, a scrubber including drain time, and a frame picker that displays both outcomes and their recorded timing. Use a time-expanded playback speed. Keep realized counts at the playhead distinct from the selected frame's full recorded result. Verify the release schedule and frame identity before generating browser data. Verify both lanes' final totals, keyboard and pointer operations, source frame synchronization, and narrow-screen layout before handoff.

Generate the data and frame sheet from the pinned assets, then serve with Python's static server. No runtime service, user identity, or external requests are required. Deploy only after a separate approval.

## Run locally

From the project root:

```sh
python3 -m http.server 8765 --bind 127.0.0.1 --directory demo/replay
```

Open <http://127.0.0.1:8765>. The committed Phase 5 report remains available from the header link. To regenerate the local fixtures from the benchmark archive and video, run `python3 benchmarks/prepare_replay.py`.

## Review checkpoint

Desktop Chrome played both traces to their reconciled outcomes, scrubbed back to frame 1 with the keyboard, and selected frame 50. The in-app browser at 375 px showed both inspector records without horizontal overflow and kept frame selection working. The preview remains local for review.

## Reference-inspired theme

Use a limestone canvas, ivory panels, near-black controls, sage and clay accents. Use rounded sans-serif typography and restrained borders. Keep the footage and scheduler results alongside one another, followed by the player and a row of frame shortcuts. The shortcuts borrow the compact tile rhythm of the reference and jump to real frames on the timeline. Preserve the recorded comparison, accessible frame picker, and narrow-screen layout. Review the theme in the local preview before deploying.

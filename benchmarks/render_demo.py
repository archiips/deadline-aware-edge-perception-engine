"""Render a short, time-expanded comparison from captured scheduler traces."""
import argparse
from bisect import bisect_right
from collections import Counter
import csv
import io
from pathlib import Path
import subprocess
from zipfile import ZipFile

from PIL import Image, ImageDraw, ImageFont

SIZE = (1280, 720)
VIDEO = (704, 396)
FPS = 25
INTRO, REPLAY, END = 3, 10, 4
INK, MUTE, BACK = "#eef6ff", "#a4b6cb", "#0b1320"
PANELS = ("#203349", "#193749")
COLORS = ("#70b8ff", "#64e3b8")


def font(size):
    return ImageFont.load_default(size=size)


def trace(archive, policy):
    path = f"mac-cpu-capture/above-1-{policy}.csv"
    with archive.open(path) as stream:
        rows = list(csv.DictReader(io.TextIOWrapper(stream)))
    assert [int(row["frame_id"]) for row in rows] == list(range(84))
    return rows


def status(rows, time_ms):
    ended = [row for row in rows if float(row["terminal_ms"]) <= time_ms]
    counts = Counter(row["outcome"] for row in ended)
    completed = [row for row in ended if row["outcome"] in ("on_time", "late")]
    newest = max(completed, key=lambda row: float(row["terminal_ms"]), default=None)
    queued = sum(bool(row["admission_ms"]) and float(row["admission_ms"]) <= time_ms
                 < float(row["dispatch_ms"] or row["terminal_ms"]) for row in rows)
    dropped = sum(count for outcome, count in counts.items()
                  if outcome not in ("on_time", "late", "source_miss"))
    return queued, counts["on_time"], counts["late"], dropped, counts["source_miss"], newest


def video_frames(path):
    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path), "-an", "-frames:v", "84",
         "-vf", f"scale={VIDEO[0]}:{VIDEO[1]}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    )
    stride = VIDEO[0] * VIDEO[1] * 3
    if len(raw) != 84 * stride:
        raise ValueError("Expected 84 decoded video frames")
    return [Image.frombytes("RGB", VIDEO, raw[offset:offset + stride]) for offset in range(0, len(raw), stride)]


def frame_view(frames, traces, release_times, time_ms, mode, duration):
    canvas = Image.new("RGB", SIZE, BACK)
    draw = ImageDraw.Draw(canvas)
    draw.text((38, 28), "Deadline-Aware Edge Perception", font=font(40), fill=INK)
    draw.text((40, 84), "MAC CPU  /  92 FPS OFFERED  /  70 MS DEADLINE  /  4 WAITING SLOTS",
              font=font(19), fill=MUTE)
    source_id = bisect_right(release_times, time_ms) - 1
    canvas.paste(frames[source_id], (38, 126))
    draw.text((38, 539), f"SHARED INPUT   /   FRAME {source_id + 1:02d} OF 84   /   SLOWED PLAYBACK", font=font(20), fill=INK)

    if mode == "intro":
        headline = "Same video, two ways to handle overload"
        caption = "Both runs replay the same 84 frames at 92 FPS. A result has 70 ms to be useful."
    elif mode == "result":
        headline = "Count the results that arrived in time"
        caption = "FIFO spent work on stale frames. Deadline-aware kept more results within 70 ms."
    else:
        headline = f"Recorded replay   +{time_ms:04.0f} ms"
        caption = "FIFO serves the oldest queued frame. Deadline-aware skips frames it estimates will finish late."
    draw.text((38, 595), headline, font=font(29), fill=INK)
    draw.text((38, 644), caption, font=font(19), fill=MUTE)
    draw.rectangle((38, 689, 1240, 693), fill="#293a50")
    draw.rectangle((38, 689, 38 + int(1202 * time_ms / duration), 693), fill=COLORS[1])

    for index, (name, rows) in enumerate(zip(("FIFO", "Deadline-aware"), traces)):
        y = 126 + index * 217
        queue, on_time, late, dropped, missed, newest = status(rows, -1 if mode == "intro" else time_ms)
        draw.rounded_rectangle((767, y, 1241, y + 198), radius=15, fill=PANELS[index])
        draw.text((790, y + 16), name, font=font(29), fill=COLORS[index])
        draw.text((790, y + 62), "QUEUE", font=font(16), fill=MUTE)
        for slot in range(4):
            x = 864 + slot * 37
            draw.rounded_rectangle((x, y + 61, x + 27, y + 80), radius=4,
                                   fill=COLORS[index] if slot < queue else "#3a5066")
        draw.text((1034, y + 60), f"{queue} / 4 occupied", font=font(16), fill=MUTE)
        for column, (label, value) in enumerate(zip(("On time", "Late", "Dropped", "Source miss"),
                                                    (on_time, late, dropped, missed))):
            x = 790 + column * 108
            draw.text((x, y + 99), str(value), font=font(28), fill=INK)
            draw.text((x, y + 133), label, font=font(15), fill=MUTE)
        if newest:
            age = float(newest["terminal_ms"]) - float(newest["release_ms"])
            result = f"Latest output: frame {int(newest['frame_id']) + 1:02d} / age {age:.0f} ms"
        else:
            result = "Waiting for first output"
        draw.text((790, y + 168), result, font=font(17), fill=MUTE)
    return canvas


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    frames = video_frames(args.video)
    with ZipFile(args.capture) as archive:
        traces = [trace(archive, policy) for policy in ("fifo", "deadline")]
    release_times = [float(row["release_ms"]) for row in traces[0]]
    if release_times != [float(row["release_ms"]) for row in traces[1]]:
        raise ValueError("The two captures do not share the same release schedule")
    duration = max(float(row["terminal_ms"]) for rows in traces for row in rows)
    args.output.mkdir(parents=True, exist_ok=True)
    poster = frame_view(frames, traces, release_times, duration * .8, "replay", duration)
    poster.save(args.output / "overload-poster.png")
    output = args.output / "fifo-vs-deadline.mp4"
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(FPS), "-i", "-", "-an",
               "-c:v", "libx264", "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        for index in range((INTRO + REPLAY + END) * FPS):
            position = index / FPS
            mode = "intro" if position < INTRO else "replay" if position < INTRO + REPLAY else "result"
            time_ms = duration * min(1, max(0, (position - INTRO) / REPLAY))
            encoder.stdin.write(frame_view(frames, traces, release_times, time_ms, mode, duration).tobytes())
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError("FFmpeg video encoding failed")


if __name__ == "__main__":
    main()

"""Input discovery, ffprobe-based inspection and single-frame access."""
import bisect
import json
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".m4v"}
STANDARD_RATES = (24000 / 1001, 24, 25, 30000 / 1001, 30, 48, 50, 60000 / 1001, 60, 90, 100, 120)


@dataclass(frozen=True)
class VideoInfo:
    path: Path
    width: int  # as displayed, i.e. after the rotation ffmpeg applies while decoding
    height: int
    fps: float  # for variable-rate sources: the constant rate they are converted to
    duration: float
    has_audio: bool
    bit_rate: int
    video_duration: float = 0.0  # of the video stream if the file states it, else of the container
    times: tuple[float, ...] | None = None  # frame times from the start; only for variable-rate sources

    @property
    def vfr(self) -> bool:
        return self.times is not None


def find_videos(path: Path, output: Path | None = None) -> list[Path]:
    """Videos under `path`. In a folder, our own products are left out: files next to their detections cache and
    everything in an `output` folder that lies inside `path`."""
    if path.is_file():
        return [path]
    root = path.resolve()
    out = output.resolve() if output else None
    skip = out if out and out != root and root in out.parents else None
    return sorted(p for p in path.rglob("*")
                  if p.suffix.lower() in VIDEO_EXTENSIONS and p.is_file()
                  and not p.with_name(p.stem + ".detections.npz").exists()
                  and not (skip and skip in p.resolve().parents))


def output_paths(source: Path, videos: list[Path], output: Path) -> dict[Path, Path]:
    """Distinct output file per video: subfolders of a `source` folder are kept, and videos that differ only in their
    extension get it in the name."""
    out = {}
    stems = [(v.parent, v.stem.lower()) for v in videos]
    for v, key in zip(videos, stems):
        folder = output / v.parent.relative_to(source) if source.is_dir() else output
        name = v.stem if stems.count(key) == 1 else f"{v.stem}_{v.suffix[1:].lower()}"
        out[v] = folder / f"{name}_anon.mp4"
    return out


def _frame_times(path: Path) -> list[float]:
    """Presentation times of the video frames (demuxing only, nothing is decoded)."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "V:0", "-show_entries", "packet=pts_time",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout
    times = []
    for line in out.splitlines():
        try:
            times.append(float(line.strip(",")))
        except ValueError:  # N/A
            pass
    return sorted(times)


def _constant_rate(times: list[float]) -> float:
    """A rate high enough to keep practically every frame, snapped to a common one."""
    steps = sorted(b - a for a, b in zip(times, times[1:]) if b > a)
    rate = min(120.0, 1 / steps[len(steps) // 10])
    near = min(STANDARD_RATES, key=lambda r: abs(r - rate))
    return near if abs(near - rate) / rate < 0.05 else round(rate, 3)


def _seconds(text) -> float:
    try:
        h, m, s = str(text).split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)
    except ValueError:
        return 0.0


def _ratio(text: str) -> float:
    num, _, den = text.partition("/")
    return float(num) / float(den) if den and float(den) else 0.0


def probe(path: Path) -> VideoInfo:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout
    data = json.loads(out)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if video is None:
        raise RuntimeError(f"{path.name} has no video stream")
    width, height = int(video["width"]), int(video["height"])
    # ffmpeg turns the picture upright while decoding, so the raw frames have the displayed size
    turn = next((d["rotation"] for d in video.get("side_data_list", []) if "rotation" in d), 0)
    if round(abs(float(turn))) % 180 == 90:
        width, height = height, width
    fps = _ratio(video["avg_frame_rate"]) or _ratio(video["r_frame_rate"])
    if not fps:
        raise RuntimeError(f"{path.name}: unknown frame rate")
    times = _frame_times(path)
    start = float(data["format"].get("start_time") or 0)
    vfr = None
    # variable if any frame is more than half a frame away from where the average rate would put it
    if len(times) > 2 and max(abs(t - times[0] - i / fps) for i, t in enumerate(times)) > 0.5 / fps + 0.002:
        fps, vfr = _constant_rate(times), tuple(t - start for t in times)
    duration = float(data["format"].get("duration", 0))
    return VideoInfo(
        path=path, width=width, height=height, fps=fps, duration=duration,
        has_audio=any(s["codec_type"] == "audio" for s in data["streams"]),
        bit_rate=int(video.get("bit_rate") or data["format"].get("bit_rate") or 0),
        video_duration=float(video.get("duration") or 0) or _seconds(video.get("tags", {}).get("DURATION")) or duration,
        times=vfr,
    )


def missing_seconds(info: VideoInfo, frames: int, start: float = 0.0, limit: float | None = None) -> float:
    """How much of the video the file declares could not be decoded (0 if it is complete)."""
    want = max(0.0, info.video_duration - start)
    want = min(want, limit) if limit else want
    gap = want - frames / info.fps
    return gap if gap > max(1.0, 3 / info.fps) else 0.0


def _seek_time(info: VideoInfo, n: int, start: float) -> float:
    """Where to seek so that the first frame at or after that point is the one a sequential decode yields as `n`."""
    if not info.vfr:
        first = math.ceil(start * info.fps - 1e-3)  # a start between two frames begins with the later one
        return max(0.0, (first + n - 0.5) / info.fps)
    first = bisect.bisect_left(info.times, start - 1e-4)
    slots = [int((t - start) * info.fps + 0.5 + 1e-4) for t in info.times[first:]]  # like ffmpeg's fps filter
    j = first + max(0, bisect.bisect_right(slots, n) - 1)
    return max(0.0, (info.times[j - 1] + info.times[j]) / 2) if j > first else start


def grab_frame(info: VideoInfo, n: int, start_seconds: float = 0.0) -> np.ndarray:
    """Decode the single BGR frame that a sequential decode from `start_seconds` yields as number `n`."""
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{_seek_time(info, n, start_seconds):.6f}", "-i", str(info.path),
         "-map", "0:V:0", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    if len(out) != info.width * info.height * 3:
        raise RuntimeError(f"cannot read frame {n} of {info.path.name}")
    return np.frombuffer(out, np.uint8).reshape(info.height, info.width, 3).copy()

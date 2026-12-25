"""Two-pass anonymization.

pass 1  decode (ffmpeg, VideoToolbox) -> detect per stream/window -> cache boxes (`<out>.detections.npz`)
plan    offline tracking over all detections (interpolate, extend both ways, drop weak tracks)
pass 2  decode again -> obscure from the plan -> encode (hevc_videotoolbox)

Detection is the slow part and its result is cached, so tracking/rendering options can be changed and re-run
without detecting again.
"""
import os
import queue
import subprocess
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from . import detections as dcache
from .detectors import FaceDetector, PlateDetector, effective_face_conf
from .media import VideoInfo, missing_seconds
from .obscure import obscure, pad_box
from .offline import FrameBox, Plan, TrackRec, build_plan, link, uncovered_candidates
from .report import Report
from .windows import merge_detections, split_windows

KINDS = ("face", "plate")

Progress = Callable[[str, int], None]  # (stage "detect"|"render", frames done), called for every frame


class Cancelled(Exception):
    """The caller set the `cancel` event; nothing partial is left on disk."""


@dataclass
class Options:
    models_dir: Path = Path("models")
    grid: tuple[int, int] = (1, 1)  # cols x rows of independent camera streams inside one frame (2x2 = mosaic)
    mode: str = "pixelate"
    cells: int = 6
    pad: float = 0.25
    face_conf: float = 0.25
    plate_conf: float = 0.25
    max_missed: int = 15  # longest gap bridged when linking, and how far weak-detection chains reach each way
    lead: int = 5  # guard frames before the earliest evidence (first strong detection or first weak-chain frame)
    tail: int = 5  # guard frames after the latest evidence (last strong detection or last weak-chain frame)
    # Detections in [weak_conf, face/plate_conf) are stored but only used to extend a strong track at either end.
    # Set it >= the normal thresholds to disable that. Lowering it needs a new detect pass.
    weak_conf: float = 0.10
    # Review only (needs review_dir): detections in [candidate_min_conf, threshold) that the plan does not hide are
    # shown as candidate cards so missed targets can be labelled; labels feed `tune` to size a lower threshold.
    candidate_min_conf: float = 0.25
    report_max_candidates: int = 200
    # Off by default: on the mosaic sample, fast-moving real plates/faces break into several 1-detection tracks
    # (IoU linking fails between frames), so min_hits=2 dropped real plates and a real face. Opt in only after
    # checking the "ODSTRANJENA" cards in the review.
    min_hits: int = 1  # tracks with fewer detections are dropped ...
    solo_conf: float = 0.5  # ... unless their best detection is at least this confident
    detect_every: int = 1
    redetect: bool = False  # ignore a cached detections file
    plate_backend: str = "coreml"  # onnxruntime provider for the plate detector: coreml | cpu
    backend: str = "native"  # face detector: native (CoreML/Neural Engine) | coreml (onnxruntime) | cpu
    bitrate: int | None = None
    limit_seconds: float | None = None
    start_seconds: float = 0.0
    report_dir: Path | None = None
    report_every: int = 60  # preview frame interval
    report_max_crops: int = 600
    review_dir: Path | None = None  # where the UNBLURRED html review goes (kept apart from the shareable report)


def _decode_cmd(src: Path, o: Options, info: VideoInfo | None = None) -> list[str]:
    cmd = ["ffmpeg", "-v", "error", "-hwaccel", "videotoolbox"]
    if o.start_seconds:
        cmd += ["-ss", str(o.start_seconds)]
    cmd += ["-i", str(src)]
    if o.limit_seconds:
        cmd += ["-t", str(o.limit_seconds)]
    if info and info.vfr:  # constant rate from here on: the raw pipe to the encoder carries no timestamps
        cmd += ["-vf", f"fps={info.fps:.6f}:start_time=0"]
    return cmd + ["-map", "0:V:0", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]


def _encode_cmd(src: Path, dst: Path, info: VideoInfo, o: Options) -> list[str]:
    bitrate = o.bitrate or info.bit_rate or 15_000_000
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
           "-s", f"{info.width}x{info.height}", "-r", f"{info.fps:.6f}", "-i", "-"]
    if info.has_audio:
        if o.start_seconds:
            cmd += ["-ss", str(o.start_seconds)]
        if o.limit_seconds:
            cmd += ["-t", str(o.limit_seconds)]
        cmd += ["-i", str(src)]
    cmd += ["-map", "0:v"] + (["-map", "1:a"] if info.has_audio else [])
    # Drop source metadata (GPS, device ids) and chapters (even untitled ones keep their times) from the anonymized copy.
    cmd += ["-map_metadata", "-1", "-map_chapters", "-1", "-c:v", "hevc_videotoolbox", "-b:v", str(bitrate), "-tag:v", "hvc1",
            "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", "-f", "mp4", str(dst)]
    return cmd


class FrameReader:
    """Iterates BGR frames from an ffmpeg decode process, reading ahead on a thread."""

    def __init__(self, cmd: list[str], width: int, height: int, depth: int = 4):
        self.shape, self.nbytes = (height, width, 3), width * height * 3
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
        self.q: queue.Queue = queue.Queue(depth)
        self.stop = threading.Event()
        self.error: BaseException | None = None
        self.closed = False
        threading.Thread(target=self._run, daemon=True).start()

    def _put(self, item) -> None:
        while not self.stop.is_set():
            try:
                self.q.put(item, timeout=0.2)
                return
            except queue.Full:
                pass

    def _run(self) -> None:
        try:
            while True:
                buf = self.proc.stdout.read(self.nbytes)
                if len(buf) < self.nbytes:
                    break
                self._put(np.frombuffer(buf, np.uint8).reshape(self.shape).copy())
        except BaseException as e:  # noqa: BLE001 - re-raised in the consumer
            self.error = e
        finally:
            self._put(None)

    def __iter__(self):
        while (f := self.q.get()) is not None:
            yield f
        if self.error:
            raise self.error

    def close(self, kill: bool = False) -> None:
        if self.closed:
            return
        self.closed = True
        self.stop.set()
        if kill:
            self.proc.kill()
        self.proc.stdout.close()
        rc = self.proc.wait()
        if rc != 0 and not kill:
            raise RuntimeError("ffmpeg decode failed (see output above)")


class FrameWriter:
    """Feeds BGR frames to an ffmpeg encode process from a thread."""

    def __init__(self, cmd: list[str], depth: int = 4):
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        self.q: queue.Queue = queue.Queue(depth)
        self.error: BaseException | None = None
        self.closed = False
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        try:
            while (f := self.q.get()) is not None:
                self.proc.stdin.write(f.tobytes())
        except BaseException as e:  # noqa: BLE001
            self.error = e
            while self.q.get() is not None:  # keep draining so producers never block
                pass

    def write(self, frame: np.ndarray) -> None:
        if self.error:
            raise self.error
        self.q.put(frame)

    def close(self, kill: bool = False) -> None:
        if self.closed:
            return
        self.closed = True
        if kill:
            self.proc.kill()
        self.q.put(None)
        self.thread.join()
        try:
            self.proc.stdin.close()
        except BrokenPipeError:
            pass
        rc = self.proc.wait()
        if not kill:
            if self.error:
                raise self.error
            if rc != 0:
                raise RuntimeError("ffmpeg encode failed (see output above)")


def _floor(strong: float, o: Options) -> float:
    """Confidence the detector itself runs at: low enough to also deliver the weak detections."""
    return min(strong, o.weak_conf)


def build_detectors(o: Options) -> dict:
    model = "yolov8l-face-960x1280." + ("mlpackage" if o.backend == "native" else "onnx")
    path = o.models_dir / model
    if not path.exists():
        raise FileNotFoundError(f"face model not found: {path} (create it with: uv run scripts/export_face_model.py; see 'Installation' in README.md)")
    return {"face": FaceDetector(path, o.backend, _floor(o.face_conf, o)),
            "plate": PlateDetector("cpu" if o.backend == "cpu" else o.plate_backend, _floor(o.plate_conf, o))}


def _meta(src: Path, info: VideoInfo, o: Options) -> dict:
    st = src.stat()
    face_model = "yolov8l-face-960x1280." + ("mlpackage" if o.backend == "native" else "onnx")
    return {"version": dcache.FORMAT_VERSION, "src_size": st.st_size, "src_mtime_ns": st.st_mtime_ns,
            "width": info.width, "height": info.height, "fps": info.fps, "grid": list(o.grid),
            "detect_every": o.detect_every, "backend": o.backend,
            "plate_backend": "cpu" if o.backend == "cpu" else o.plate_backend,
            "start": o.start_seconds, "limit": o.limit_seconds, "face_model": face_model,
            "plate_model": PlateDetector.MODEL,
            "face_floor": effective_face_conf(_floor(o.face_conf, o), o.backend),
            "plate_floor": _floor(o.plate_conf, o)}


def _geometry(info: VideoInfo, o: Options):
    cols, rows = o.grid
    sw, sh = info.width // cols, info.height // rows
    return sw, sh, [(c * sw, r * sh) for r in range(rows) for c in range(cols)]


def detect_pass(src: Path, info: VideoInfo, o: Options, detectors: dict, meta: dict,
                progress: Progress | None = None, cancel: threading.Event | None = None) -> dcache.Detections:
    face = detectors["face"]
    sw, sh, streams = _geometry(info, o)
    windows = split_windows(sw, sh, face.w, face.h)

    def detect(frame, sx, sy, win, kind):
        x1, y1, x2, y2 = win
        out = detectors[kind](frame[sy + y1:sy + y2, sx + x1:sx + x2])
        return [np.array([b[0] + x1, b[1] + y1, b[2] + x1, b[3] + y1, b[4]]) for b in out]

    rows: dict[tuple[int, str], list] = {(i, k): [] for i in range(len(streams)) for k in KINDS}

    def collect(idx, futures):
        for (i, k), fs in futures.items():
            dets = [b for f in fs for b in f.result()]
            for b in merge_detections(dets) if len(windows) > 1 else dets:
                rows[(i, k)].append([idx, *b])

    reader = FrameReader(_decode_cmd(src, o, info), info.width, info.height)
    pool = ThreadPoolExecutor(max_workers=8)
    pending: deque = deque()  # a couple of frames in flight keep the accelerator busy while results are collected
    n, t0, ok = 0, time.perf_counter(), False
    try:
        for frame in reader:
            if cancel and cancel.is_set():
                raise Cancelled
            if n % o.detect_every == 0:
                pending.append((n, {(i, k): [pool.submit(detect, frame, sx, sy, w, k) for w in windows]
                                    for i, (sx, sy) in enumerate(streams) for k in KINDS}))
            n += 1
            if len(pending) > 2:
                collect(*pending.popleft())
            if progress:
                progress("detect", n)
            if n % 100 == 0:
                print(f"[detect] {n} frames, {n / (time.perf_counter() - t0):.1f} fps", file=sys.stderr, flush=True)
        while pending:
            collect(*pending.popleft())
        reader.close()
        ok = True
    finally:
        pool.shutdown(wait=ok, cancel_futures=not ok)
        if not ok:
            reader.close(kill=True)
    meta = dict(meta, seconds_detect=round(time.perf_counter() - t0, 1))
    return dcache.Detections(meta, n, {k: np.array(v, dtype=np.float32).reshape(-1, 6) for k, v in rows.items() if v})


def make_plan(d: dcache.Detections, o: Options) -> Plan:
    strong = {"face": effective_face_conf(o.face_conf, o.backend), "plate": o.plate_conf}
    weak = {"face": effective_face_conf(_floor(o.face_conf, o), o.backend), "plate": _floor(o.plate_conf, o)}
    keys = [(s, k) for s in range(o.grid[0] * o.grid[1]) for k in KINDS]
    per = {key: d.per_frame(*key, strong[key[1]]) for key in keys}
    # weak evidence: stored detections that did not make the strong threshold
    weak_per = {}
    for s, k in keys:
        if weak[k] < strong[k]:
            weak_per[(s, k)] = [None if fr is None else [x for x in fr if x[4] < strong[k]]
                                for fr in d.per_frame(s, k, weak[k])]
    return build_plan(per, d.n_frames, o.max_missed, o.min_hits, o.solo_conf, o.lead, weak_per, o.tail)


def candidate_tracks(d: dcache.Detections, o: Options) -> list[TrackRec]:
    """All tracks of detections in [candidate_min_conf, threshold), hidden by the plan or not."""
    strong = {"face": effective_face_conf(o.face_conf, o.backend), "plate": o.plate_conf}
    low = {"face": effective_face_conf(o.candidate_min_conf, o.backend), "plate": o.candidate_min_conf}
    cands = []
    for s in range(o.grid[0] * o.grid[1]):
        for k in KINDS:
            if low[k] >= strong[k]:
                continue
            per = [None if fr is None else [x for x in fr if x[4] < strong[k]] for fr in d.per_frame(s, k, low[k])]
            cands += link(per, k, s, o.max_missed)
    return cands


def add_candidates(d: dcache.Detections, o: Options, plan: Plan) -> None:
    sw, sh = d.meta["width"] // o.grid[0], d.meta["height"] // o.grid[1]
    plan.candidates = uncovered_candidates(candidate_tracks(d, o), plan.frames,
                                           lambda b: pad_box(b, o.pad, 4, sw, sh))
    plan.cand_frames = [[] for _ in range(d.n_frames)]
    for t in plan.candidates:
        for f, b, c in zip(t.frames, t.boxes, t.confs):
            plan.cand_frames[f].append(FrameBox(t.kind, t.stream, t.id, b, c, 0))


def render_pass(src: Path, dst: Path, info: VideoInfo, o: Options, plan: Plan, report: Report | None,
                progress: Progress | None = None, cancel: threading.Event | None = None) -> int:
    """Writes `<dst>.part`, renamed to `dst` only after a clean finish. Returns the number of frames."""
    sw, sh, streams = _geometry(info, o)
    part = dst.with_name(dst.name + ".part")
    reader = FrameReader(_decode_cmd(src, o, info), info.width, info.height)
    writer = FrameWriter(_encode_cmd(src, part, info, o))
    n, t0, ok = 0, time.perf_counter(), False

    def px_of(fb):
        sx, sy = streams[fb.stream]
        p = pad_box(fb.box, o.pad, 4, sw, sh)
        return (p[0] + sx, p[1] + sy, p[2] + sx, p[3] + sy)

    try:
        for frame in reader:
            if cancel and cancel.is_set():
                raise Cancelled
            if n >= len(plan.frames):
                raise RuntimeError(f"frame count mismatch: render pass got more than the {len(plan.frames)} "
                                   "frames seen while detecting; refusing to write an unobscured tail")
            todo = [(fb, px_of(fb)) for fb in plan.frames[n]]
            if report:
                for fb, px in todo:
                    report.observe(n, fb.stream, fb.kind, fb, frame, px)
                for fb in plan.dropped[n]:
                    report.observe(n, fb.stream, fb.kind, fb, frame, px_of(fb), dropped=True)
                for fb in (plan.cand_frames[n] if plan.cand_frames else ()):
                    report.observe(n, fb.stream, fb.kind, fb, frame, px_of(fb), candidate=True)
            for _, px in todo:
                obscure(frame, px, o.mode, o.cells)
            if report:
                report.preview(n, frame, [(fb.kind, fb.id, fb, px) for fb, px in todo])
            writer.write(frame)
            n += 1
            if progress:
                progress("render", n)
            if n % 200 == 0:
                print(f"[render] {n}/{len(plan.frames)} frames, {n / (time.perf_counter() - t0):.1f} fps",
                      file=sys.stderr, flush=True)
        if n != len(plan.frames):
            raise RuntimeError(f"frame count mismatch: rendered {n}, detected {len(plan.frames)}")
        reader.close()
        writer.close()
        ok = True
    finally:
        if not ok:  # error or Ctrl-C: leave no ffmpeg running and no partial file behind
            for closer in (reader, writer):
                try:
                    closer.close(kill=True)
                except Exception:  # noqa: BLE001 - already failing; the original error is what matters
                    pass
            part.unlink(missing_ok=True)
    os.replace(part, dst)
    return n


def cache_path(dst: Path) -> Path:
    return dst.with_name(dst.stem + ".detections.npz")


def get_detections(src: Path, dst: Path, info: VideoInfo, o: Options,
                   detectors: dict | Callable[[], dict] | None = None, progress: Progress | None = None,
                   cancel: threading.Event | None = None) -> tuple[dcache.Detections, bool]:
    """(detections, reused): the cache next to `dst` if it fits, else a new detect pass that is then cached."""
    path = cache_path(dst)
    meta = _meta(src, info, o)
    d = None if o.redetect else dcache.load(path)
    if d is not None:
        why = dcache.reusable(d.meta, meta)
        if why is None:
            print(f"reusing detections {path.name} ({d.n_frames} frames)", file=sys.stderr)
            return d, True
        print(f"detections cache not reusable: {why}", file=sys.stderr)
    dets = detectors() if callable(detectors) else (detectors or build_detectors(o))
    d = detect_pass(src, info, o, dets, meta, progress, cancel)
    dcache.save(path, d)
    return d, False


def anonymize(src: Path, dst: Path, info: VideoInfo, o: Options,
              detectors: dict | Callable[[], dict] | None = None, progress: Progress | None = None,
              cancel: threading.Event | None = None) -> dict:
    """`detectors` is {"face": f, "plate": p} (f needs .w/.h), or a factory called only if detection is needed
    (a reusable cache avoids loading the models at all). Injectable for tests."""
    d, reused = get_detections(src, dst, info, o, detectors, progress, cancel)

    plan = make_plan(d, o)
    if o.report_dir and o.review_dir:
        add_candidates(d, o, plan)
    report = (Report(o.report_dir, dst.stem, info.fps, o.report_every, o.report_max_crops, o.review_dir,
                     o.report_max_candidates) if o.report_dir else None)
    t0 = time.perf_counter()
    n = render_pass(src, dst, info, o, plan, report, progress, cancel)
    kept = [t for t in plan.tracks if not t.dropped]
    detect_s = 0 if reused else d.meta.get("seconds_detect", 0)
    res = {"frames": n, "seconds": detect_s + time.perf_counter() - t0,
           "detections_reused": reused,
           "missing_seconds": missing_seconds(info, n, o.start_seconds, o.limit_seconds),
           "box_frames": {k: sum(1 for f in plan.frames for fb in f if fb.kind == k) for k in KINDS},
           "tracks": {k: sum(1 for t in kept if t.kind == k) for k in KINDS},
           "weak_support": {"tracks": sum(1 for t in kept if t.pre or t.post),
                            "before": sum(len(t.pre) for t in kept), "after": sum(len(t.post) for t in kept),
                            "frames": sum(len(t.pre) + len(t.post) for t in kept)},
           "dropped_tracks": {k: sum(1 for t in plan.tracks if t.dropped and t.kind == k) for k in KINDS}}
    if report:
        res["report"] = {"dir": str(report.dir), "tracks": report.finish(n)}
    return res

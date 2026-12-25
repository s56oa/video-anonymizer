"""Offline (whole-video) tracking: link per-frame detections into tracks, drop weak ones, and expand each kept
track to a box on every frame it should be obscured.

Because all detections are known up front (unlike the old streaming tracker), a track is filled in by
interpolation between detections and extended *before* its first detection as well as after its last one, so a
target that the detector only picked up a few frames late is still covered from the start.

Extension before the first and after the last detection is evidence-based: weak detections (below the normal
threshold but above the weak floor) that chain outwards from the first/last strong detection extend the track to
where the detector already saw something, plus a short fixed guard (`lead` before, `tail` after). Without such
evidence the track is not stretched by much (a long blind extension covered mostly empty background on the sample:
only ~2 of 15 frames before the first detection had any weak detection).
"""
from dataclasses import dataclass, field

import numpy as np

from .tracker import BoxTracker, iou

WEAK_MATCH_IOU = 0.1  # weak detections are blurrier/smaller, so the chain gate is looser than for linking
WEAK_MAX_GAP = 2  # consecutive detector-run frames without weak support before the backward chain stops
EXTRAPOLATE_MAX = 5  # frames of velocity extrapolation beyond the first/last detection, then the box is held
VEL_DAMPING = 0.5


@dataclass
class TrackRec:
    kind: str
    stream: int
    id: int
    frames: list[int] = field(default_factory=list)
    boxes: list[np.ndarray] = field(default_factory=list)
    confs: list[float] = field(default_factory=list)
    dropped: bool = False
    # weak-detection chains next to the strong detections, in frame order: (frame, box, conf)
    pre: list[tuple[int, np.ndarray, float]] = field(default_factory=list)  # before the first strong detection
    post: list[tuple[int, np.ndarray, float]] = field(default_factory=list)  # after the last one

    @property
    def max_conf(self) -> float:
        return max(self.confs)


@dataclass(frozen=True)
class FrameBox:
    kind: str
    stream: int
    id: int
    box: np.ndarray
    conf: float  # confidence of the nearest real detection
    missed: int  # 0 = detected on this frame, otherwise interpolated/extended


def link(per_frame: list[list[np.ndarray] | None], kind: str, stream: int, max_gap: int) -> list[TrackRec]:
    """`per_frame[f]` are (x1, y1, x2, y2, conf) detections, or None for frames where no detector ran.
    A track survives up to `max_gap` consecutive detector-run frames without a match."""
    tr = BoxTracker(max_missed=max_gap)
    recs: dict[int, TrackRec] = {}
    for f, dets in enumerate(per_frame):
        if dets is None:
            continue
        tr.update(dets)
        for t in tr.tracks:
            if t.last_det >= 0:
                r = recs.setdefault(t.id, TrackRec(kind, stream, t.id))
                r.frames.append(f)
                r.boxes.append(np.asarray(dets[t.last_det][:4], dtype=float))
                r.confs.append(float(dets[t.last_det][4]))
    return list(recs.values())


def select(tracks: list[TrackRec], min_hits: int, solo_conf: float) -> None:
    """Mark tracks with fewer than `min_hits` detections as dropped unless one detection is confident enough."""
    for t in tracks:
        t.dropped = len(t.frames) < min_hits and t.max_conf < solo_conf


def _chain(weak: list[list[np.ndarray] | None], frame: int, box: np.ndarray, step: int, reach: int):
    """Weak detections chained from (frame, box) in direction `step` (-1 backwards, +1 forwards)."""
    cur, misses, found = box, 0, []
    for k in range(1, reach + 1):
        f = frame + step * k
        if not 0 <= f < len(weak):
            break
        dets = weak[f]
        if dets is None:  # detector did not run on this frame: no information either way
            continue
        best, best_iou = None, WEAK_MATCH_IOU
        for d in dets:
            i = iou(cur, d[:4])
            if i > best_iou:
                best, best_iou = d, i
        if best is None:
            misses += 1
            if misses > WEAK_MAX_GAP:
                break
            continue
        misses, cur = 0, np.asarray(best[:4], dtype=float)
        found.append((f, cur, float(best[4])))
    return found


def attach_weak(t: TrackRec, weak: list[list[np.ndarray] | None], reach: int) -> None:
    """Chain weak detections outwards from the track's first (backwards) and last (forwards) strong detection, up
    to `reach` frames each way (strict gate; a chain stops after WEAK_MAX_GAP consecutive misses).
    Fills `t.pre` (earliest first) and `t.post`."""
    t.pre = _chain(weak, t.frames[0], t.boxes[0], -1, reach)[::-1]
    t.post = _chain(weak, t.frames[-1], t.boxes[-1], +1, reach)


def expand(t: TrackRec, n_frames: int, tail: int, lead: int) -> dict[int, tuple[np.ndarray, float, int]]:
    """frame -> (box, conf, missed). Interpolates between detections; extends `lead` frames before the earliest
    evidence (first weak-chain frame, else first detection) and `tail` frames after the latest one."""
    out: dict[int, tuple[np.ndarray, float, int]] = {}
    strong = list(zip(t.frames, t.boxes, t.confs))
    recs = sorted(t.pre, key=lambda r: r[0]) + strong + sorted(t.post, key=lambda r: r[0])
    for f, b, c in t.pre + t.post:
        out[f] = (b, c, 1)
    for f, b, c in strong:
        out[f] = (b, c, 0)
    for (f0, b0, c0), (f1, b1, c1) in zip(recs, recs[1:]):
        for f in range(f0 + 1, f1):
            a = (f - f0) / (f1 - f0)
            out[f] = ((1 - a) * b0 + a * b1, c0 if a < 0.5 else c1, 1)

    def vel(a, b) -> np.ndarray:  # per-frame velocity between two records, damped
        return (b[1] - a[1]) / max(1, b[0] - a[0]) * VEL_DAMPING

    v_tail = vel(recs[-2], recs[-1]) if len(recs) > 1 else np.zeros(4)
    v_head = vel(recs[0], recs[1]) if len(recs) > 1 else np.zeros(4)
    last, first = recs[-1], recs[0]
    for k in range(1, tail + 1):
        if last[0] + k < n_frames:
            out[last[0] + k] = (last[1] + v_tail * min(k, EXTRAPOLATE_MAX), last[2], 1)
    for k in range(1, lead + 1):
        if first[0] - k >= 0:
            out[first[0] - k] = (first[1] - v_head * min(k, EXTRAPOLATE_MAX), first[2], 1)
    return out


@dataclass
class Plan:
    frames: list[list[FrameBox]]  # per frame: boxes to obscure
    dropped: list[list[FrameBox]]  # per frame: detections of dropped tracks (reported, not obscured)
    tracks: list[TrackRec]
    # review-only: tracks of detections below the threshold that the plan leaves (mostly) unobscured
    candidates: list[TrackRec] = field(default_factory=list)
    cand_frames: list[list[FrameBox]] = field(default_factory=list)  # per frame: their detections


def build_plan(per_frame_by_key: dict[tuple[int, str], list], n_frames: int, max_missed: int, min_hits: int,
               solo_conf: float, lead: int = 5,
               weak_by_key: dict[tuple[int, str], list] | None = None, tail: int = 5) -> Plan:
    """`max_missed` = longest gap bridged when linking and how far the weak-evidence chains may reach each way.
    `lead`/`tail` = guard frames before the earliest / after the latest evidence."""
    frames: list[list[FrameBox]] = [[] for _ in range(n_frames)]
    dropped: list[list[FrameBox]] = [[] for _ in range(n_frames)]
    all_tracks: list[TrackRec] = []
    for (stream, kind), per_frame in sorted(per_frame_by_key.items()):
        tracks = link(per_frame, kind, stream, max_missed)
        select(tracks, min_hits, solo_conf)
        all_tracks += tracks
        for t in tracks:
            if t.dropped:
                for f, b, c in zip(t.frames, t.boxes, t.confs):
                    dropped[f].append(FrameBox(kind, stream, t.id, b, c, 0))
                continue
            if weak_by_key and (stream, kind) in weak_by_key:
                attach_weak(t, weak_by_key[(stream, kind)], max_missed)
            for f, (b, c, missed) in expand(t, n_frames, tail, lead).items():
                frames[f].append(FrameBox(kind, stream, t.id, b, c, missed))
    return Plan(frames, dropped, all_tracks)


def is_hidden(box: np.ndarray, stream: int, frame_boxes: list[FrameBox], pad, cover_thr: float = 0.5) -> bool:
    """True if at least `cover_thr` of `box` lies inside one padded plan box of the same stream (any kind: pixels
    hidden by a plate box are hidden for a face too). `pad` maps a plan box to the padded box actually obscured."""
    area = max(0.0, (box[2] - box[0]) * (box[3] - box[1]))
    for fb in frame_boxes:
        if fb.stream != stream:
            continue
        p = pad(fb.box)
        ix = max(0.0, min(box[2], p[2]) - max(box[0], p[0]))
        iy = max(0.0, min(box[3], p[3]) - max(box[1], p[1]))
        if area > 0 and ix * iy / area >= cover_thr:
            return True
    return False


def uncovered_candidates(cands: list[TrackRec], plan_frames: list[list[FrameBox]], pad, cover_thr: float = 0.5,
                         min_uncovered: float = 0.5) -> list[TrackRec]:
    """Candidate tracks of which at least `min_uncovered` of the detections are not hidden by the plan."""
    return [t for t in cands
            if sum(not is_hidden(b, t.stream, plan_frames[f], pad, cover_thr) for f, b in zip(t.frames, t.boxes))
            / len(t.frames) >= min_uncovered]

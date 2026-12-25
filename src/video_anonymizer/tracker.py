"""Greedy IoU box tracker whose only job is to keep obscuring a target through missed detections."""
from dataclasses import dataclass, field

import numpy as np


def iou(a: np.ndarray, b: np.ndarray) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


@dataclass
class Track:
    box: np.ndarray
    id: int = 0
    conf: float = 1.0  # confidence of the last matched detection
    vel: np.ndarray = field(default_factory=lambda: np.zeros(4))
    missed: int = 0
    last_det: int = -1  # index into the latest update()'s detections this track matched, -1 if none

    def predicted(self) -> np.ndarray:
        return self.box + self.vel * min(self.missed, 5)


class BoxTracker:
    """Tracks keep emitting their (extrapolated) box for `max_missed` frames after the last detection."""

    def __init__(self, max_missed: int = 15, match_iou: float = 0.2):
        self.max_missed = max_missed
        self.match_iou = match_iou
        self.tracks: list[Track] = []
        self._next_id = 0

    def update(self, dets: list[np.ndarray]) -> list[np.ndarray]:
        """`dets` are (x1, y1, x2, y2[, confidence]) arrays."""
        unmatched = list(range(len(dets)))
        pairs = sorted(
            ((iou(t.predicted(), dets[d][:4]), ti, d) for ti, t in enumerate(self.tracks) for d in unmatched),
            reverse=True,
        )
        used_t: set[int] = set()
        used_d: set[int] = set()
        for score, ti, d in pairs:
            if score < self.match_iou:
                break
            if ti in used_t or d in used_d:
                continue
            t = self.tracks[ti]
            new = np.asarray(dets[d][:4], dtype=float)
            t.conf = float(dets[d][4]) if len(dets[d]) > 4 else 1.0
            t.vel = 0.5 * t.vel + 0.5 * (new - t.box) / (t.missed + 1)
            t.box, t.missed, t.last_det = new, 0, d
            used_t.add(ti)
            used_d.add(d)
        for ti, t in enumerate(self.tracks):
            if ti not in used_t:
                t.missed += 1
                t.last_det = -1
        for d in range(len(dets)):
            if d not in used_d:
                conf = float(dets[d][4]) if len(dets[d]) > 4 else 1.0
                self.tracks.append(Track(np.asarray(dets[d][:4], dtype=float), self._next_id, conf, last_det=d))
                self._next_id += 1
        self.tracks = [t for t in self.tracks if t.missed <= self.max_missed]
        return self.boxes()

    def coast(self) -> list[np.ndarray]:
        """Advance one frame without detections."""
        return self.update([])

    def boxes(self) -> list[np.ndarray]:
        return [t.predicted() for t in self.tracks]

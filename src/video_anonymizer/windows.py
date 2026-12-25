"""Splitting a camera stream into detector-sized windows and merging detections across overlapping windows."""
import math

import numpy as np

OVERLAP_PX = 128  # at least a plate/face wide, so an object cut by one window is whole in its neighbour


def split_windows(w: int, h: int, max_w: int, max_h: int, overlap: int = OVERLAP_PX) -> list[tuple[int, int, int, int]]:
    """Fewest windows needed to cover w x h with `overlap` px shared between neighbours.

    A stream that fits in one window yields a single window. Otherwise windows are at most a few % larger than
    max_w x max_h (the detector letterboxes them down) instead of adding a row/column of windows.
    """
    def axis(n: int, m: int) -> list[tuple[int, int]]:
        if n <= m:
            return [(0, n)]
        k = math.ceil(n / m)
        size = math.ceil((n + (k - 1) * overlap) / k)
        return [(round(i * (n - size) / (k - 1)), round(i * (n - size) / (k - 1)) + size) for i in range(k)]

    return [(x1, y1, x2, y2) for y1, y2 in axis(h, max_h) for x1, x2 in axis(w, max_w)]


def merge_detections(dets: list[np.ndarray], iou_thr: float = 0.5, contain_thr: float = 0.8) -> list[np.ndarray]:
    """Keep the most confident box among duplicates seen by several windows, including a box that is mostly
    contained in a better one (an object cut by a window edge)."""
    kept: list[np.ndarray] = []
    for d in sorted(dets, key=lambda b: -b[4]):
        area = max(0.0, (d[2] - d[0]) * (d[3] - d[1]))
        dup = False
        for k in kept:
            ix = max(0.0, min(d[2], k[2]) - max(d[0], k[0]))
            iy = max(0.0, min(d[3], k[3]) - max(d[1], k[1]))
            inter = ix * iy
            union = area + (k[2] - k[0]) * (k[3] - k[1]) - inter
            if (union > 0 and inter / union > iou_thr) or (area > 0 and inter / area > contain_thr):
                dup = True
                break
        if not dup:
            kept.append(d)
    return kept

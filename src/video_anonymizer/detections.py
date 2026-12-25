"""On-disk cache of pass-1 detections (boxes only, no pixels) so tracking/rendering can be re-run without
re-running the (slow) detectors."""
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

FORMAT_VERSION = 1
# These must match exactly for a cache to be reusable; thresholds are checked separately (may only be raised).
FIXED_KEYS = ("version", "src_size", "src_mtime_ns", "width", "height", "fps", "grid", "detect_every", "backend",
              "plate_backend", "start", "limit", "face_model", "plate_model")


@dataclass
class Detections:
    meta: dict
    n_frames: int
    boxes: dict[tuple[int, str], np.ndarray] = field(default_factory=dict)  # (N, 6): frame, x1, y1, x2, y2, conf

    def per_frame(self, stream: int, kind: str, min_conf: float) -> list[list[np.ndarray] | None]:
        """Detections per frame at `min_conf`; None where no detector ran (frames skipped by detect_every)."""
        every = self.meta["detect_every"]
        out: list[list[np.ndarray] | None] = [[] if f % every == 0 else None for f in range(self.n_frames)]
        arr = self.boxes.get((stream, kind))
        if arr is not None:
            for row in arr[arr[:, 5] >= min_conf]:
                out[int(row[0])].append(row[1:6].astype(float))
        return out


def save(path: Path, d: Detections) -> None:
    tmp = path.with_name(path.name + ".part.npz")
    arrays = {f"d_{s}_{k}": a for (s, k), a in d.boxes.items()}
    np.savez_compressed(tmp, meta=json.dumps(d.meta), n_frames=d.n_frames, **arrays)
    os.replace(tmp, path)


def load(path: Path) -> Detections | None:
    try:
        with np.load(path, allow_pickle=False) as z:
            boxes = {}
            for name in z.files:
                if name.startswith("d_"):
                    _, s, k = name.split("_")
                    boxes[(int(s), k)] = z[name]
            return Detections(json.loads(str(z["meta"])), int(z["n_frames"]), boxes)
    except (OSError, ValueError, KeyError):
        return None


def same_source(cached: dict, src: Path) -> bool:
    """Whether a cache was made from this very file (by size and modification time)."""
    st = src.stat()
    return (cached.get("src_size"), cached.get("src_mtime_ns")) == (st.st_size, st.st_mtime_ns)


def reusable(cached: dict, now: dict) -> str | None:
    """None if `cached` can serve a run described by `now`, else the reason it cannot."""
    for k in FIXED_KEYS:
        if cached.get(k) != now.get(k):
            return f"{k} changed ({cached.get(k)!r} -> {now.get(k)!r})"
    for k in ("face_floor", "plate_floor"):
        if now[k] < cached[k] - 1e-9:
            return f"{k} lowered ({cached[k]} -> {now[k]}); detections below it were never stored"
    return None

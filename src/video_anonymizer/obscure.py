import cv2
import numpy as np


def pad_box(box, frac: float, min_px: int, w: int, h: int) -> tuple[int, int, int, int]:
    x1, y1, x2, y2 = box
    px = max(min_px, frac * (x2 - x1))
    py = max(min_px, frac * (y2 - y1))
    return (max(0, int(x1 - px)), max(0, int(y1 - py)), min(w, int(np.ceil(x2 + px))), min(h, int(np.ceil(y2 + py))))


def obscure(img: np.ndarray, box: tuple[int, int, int, int], mode: str = "pixelate", cells: int = 6) -> None:
    """In place. `cells` is the number of pixel blocks across the box's longer side (lower = stronger)."""
    x1, y1, x2, y2 = box
    if x2 <= x1 or y2 <= y1:
        return
    roi = img[y1:y2, x1:x2]
    if mode == "mask":
        roi[:] = 0
        return
    h, w = roi.shape[:2]
    scale = cells / max(w, h)
    small = cv2.resize(roi, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
    roi[:] = cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)

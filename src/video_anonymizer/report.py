"""Verification report written next to the anonymized video.

Contents of `<stem>_report/` (shareable, derived from the anonymized output):
- `report.json`: per-track stats (key = "<kind>:<stream>:<id>")
- `frame_*.jpg`: sampled frames of the *anonymized* output with labelled boxes and a legend

Only with `review_dir` (kept apart on purpose), `<stem>_review_PRIVATE/review_UNBLURRED.html`: self-contained page
with crops of the ORIGINAL frames where every track can be marked correct / false; exports `<stem>_labels.json`
for `video-anonymizer tune`. It contains unblurred faces/plates and must not be shared.
"""
import os
import base64
import json
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .report_html import render_html

COLORS = {"face": (0, 0, 255), "plate": (0, 215, 255)}  # BGR
NAMES = {"face": "FACE", "plate": "PLATE"}
THUMB = 128  # longest side of stored crops


@dataclass
class TrackStats:
    stream: int
    kind: str
    id: int
    first: int
    last: int = 0
    detected: int = 0
    coasted: int = 0
    max_conf: float = 0.0
    dropped: bool = False  # removed by the min-hits rule: reported for review but not obscured
    candidate: bool = False  # below-threshold detections the plan does not hide (review only)
    crop: np.ndarray | None = field(default=None, repr=False)

    @property
    def key(self) -> str:
        return f"{'cand:' if self.candidate else ''}{self.kind}:{self.stream}:{self.id}"


class Report:
    def __init__(self, out_dir: Path, stem: str, fps: float, every: int = 60, max_crops: int = 600,
                 review_dir: Path | None = None, max_candidates: int = 200):
        self.dir = out_dir / f"{stem}_report"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.stem, self.fps, self.every, self.max_crops = stem, fps, every, max_crops
        self.max_candidates = max_candidates
        self.review_dir = review_dir / f"{stem}_review_PRIVATE" if review_dir else None
        self.tracks: dict[tuple[int, str, int], TrackStats] = {}

    def observe(self, n: int, stream: int, kind: str, t, frame: np.ndarray, px: tuple[int, int, int, int],
                dropped: bool = False, candidate: bool = False) -> None:
        """Call per live track per frame, BEFORE the box is obscured. `px` is the padded box in frame coordinates."""
        s = self.tracks.setdefault((stream, "cand:" + kind if candidate else kind, t.id),
                                   TrackStats(stream, kind, t.id, n, candidate=candidate))
        s.last = n
        s.dropped = s.dropped or dropped
        if t.missed:
            s.coasted += 1
            return
        s.detected += 1
        if t.conf > s.max_conf:
            s.max_conf = t.conf
            crop = frame[px[1]:px[3], px[0]:px[2]]
            if self.review_dir is not None and crop.size:  # crops are original pixels: keep them only for the review
                k = THUMB / max(crop.shape[:2])
                s.crop = cv2.resize(crop, None, fx=min(1.0, k), fy=min(1.0, k), interpolation=cv2.INTER_AREA)

    def preview(self, n: int, frame: np.ndarray, labelled: list[tuple[str, int, object, tuple]]) -> None:
        """Call AFTER obscuring: draws labelled outlines on the anonymized frame, plus a legend."""
        if n % self.every:
            return
        img = frame.copy()
        for kind, tid, t, px in labelled:
            c = COLORS[kind]
            held = bool(t.missed)
            cv2.rectangle(img, px[:2], px[2:], c, 1 if held else 3)
            text = f"{NAMES[kind]} #{tid} {t.conf:.2f}" + (" held" if held else "")
            cv2.putText(img, text, (px[0], max(18, px[1] - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.8, c, 2)
        self._legend(img)
        scale = 1600 / img.shape[1]
        cv2.imwrite(str(self.dir / f"frame_{n:06d}_{n / self.fps:07.1f}s.jpg"), cv2.resize(img, None, fx=scale, fy=scale),
                    [cv2.IMWRITE_JPEG_QUALITY, 85])

    @staticmethod
    def _legend(img: np.ndarray) -> None:
        lines = [(COLORS["face"], "FACE"), (COLORS["plate"], "PLATE"), ((255, 255, 255), "thick = detected now, thin = held")]
        cv2.rectangle(img, (0, 0), (img.shape[1], 40), (0, 0, 0), -1)
        x = 10
        for color, text in lines:
            cv2.rectangle(img, (x, 10), (x + 20, 30), color, -1)
            cv2.putText(img, text, (x + 28, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
            x += 28 + 16 * len(text) + 40
        cv2.putText(img, "label: KIND #id confidence", (x, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)

    @staticmethod
    def _row(s: "TrackStats", fps: float) -> dict:
        return dict(key=s.key, id=s.id, stream=s.stream, kind=s.kind, first_frame=s.first, last_frame=s.last,
                    first_s=round(s.first / fps, 2), last_s=round(s.last / fps, 2),
                    detected_frames=s.detected, coasted_frames=s.coasted, max_conf=round(s.max_conf, 3),
                    dropped=s.dropped)

    def finish(self, frames: int) -> dict:
        allstats = sorted(self.tracks.values(), key=lambda s: (s.first, s.key))
        ordered = [s for s in allstats if not s.candidate]
        cands = [s for s in allstats if s.candidate]
        rows = [self._row(s, self.fps) for s in ordered]
        summary = {k: sum(1 for r in rows if r["kind"] == k and not r["dropped"]) for k in COLORS}
        summary.update({f"dropped_{k}": sum(1 for r in rows if r["kind"] == k and r["dropped"]) for k in COLORS})
        summary.update({f"candidates_{k}": sum(1 for s in cands if s.kind == k) for k in COLORS} if cands else {})
        (self.dir / "report.json").write_text(json.dumps(
            {"video": self.stem, "frames": frames, "fps": self.fps, "tracks_by_kind": summary, "tracks": rows,
             "candidates": [self._row(s, self.fps) for s in cands]}, indent=1))
        if self.review_dir is not None:
            self._html(ordered, cands)
        return summary

    @staticmethod
    def _sample(stats: list["TrackStats"], limit: int) -> list["TrackStats"]:
        with_crop = sorted((s for s in stats if s.crop is not None), key=lambda s: s.max_conf)
        if len(with_crop) > limit:  # even sample across the confidence range, not just the weakest
            idx = np.linspace(0, len(with_crop) - 1, limit).round().astype(int)
            with_crop = [with_crop[i] for i in idx]
        return with_crop

    def _html(self, ordered: list[TrackStats], cands: list[TrackStats]) -> None:
        with_crop = self._sample(ordered, self.max_crops)
        for kind in COLORS:  # per kind, so each has enough labelled candidates for `tune`
            with_crop += self._sample([c for c in cands if c.kind == kind], self.max_candidates)
        cards = []
        for s in with_crop:
            ok, buf = cv2.imencode(".jpg", s.crop, [cv2.IMWRITE_JPEG_QUALITY, 75])
            cards.append(dict(key=s.key, kind=s.kind, stream=s.stream, id=s.id, conf=round(s.max_conf, 3),
                              detected=s.detected, held=s.coasted, t=round(s.first / self.fps, 1), drop=s.dropped,
                              cand=s.candidate,
                              img="data:image/jpeg;base64," + base64.b64encode(buf).decode()))
        self.review_dir.mkdir(parents=True, exist_ok=True)
        previews = [os.path.relpath(p, self.review_dir) for p in sorted(self.dir.glob("frame_*.jpg"))]
        (self.review_dir / "review_UNBLURRED.html").write_text(
            render_html(self.stem, cards, previews, total=len(ordered)), encoding="utf-8")
        (self.review_dir / "README_PRIVATE.txt").write_text(
            "Contains unblurred faces and license plates from the source video. Do not share or publish.\n")

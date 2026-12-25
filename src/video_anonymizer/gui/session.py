"""State and logic behind the window, free of any GUI toolkit so it can be tested.

Every public method of `Session` is callable from the page and returns JSON-ready data. User-facing messages come from
`locales/` in the language chosen in the window.

Labels are stored as anchors (kind, stream, frame, box of the track's best detection), not as track ids: ids are
renumbered whenever a threshold changes, an anchor stays valid for every setting.
"""
import base64
import hashlib
import itertools
import json
import math
import os
import shutil
import subprocess
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .. import detections as dcache
from ..detectors import NATIVE_CONF_OFFSET
from ..i18n import languages, say
from ..media import VIDEO_EXTENSIONS, VideoInfo, grab_frame, missing_seconds, probe
from ..obscure import obscure, pad_box
from ..offline import Plan, TrackRec, is_hidden
from ..pipeline import (KINDS, Cancelled, Options, _geometry, _meta, add_candidates, anonymize, build_detectors,
                        cache_path, candidate_tracks, get_detections, make_plan)
from ..tracker import iou

PREVIEW_WIDTH = 1600
TIMELINE_BINS = 600
# name -> (type, min, max); anything else sent by the page is ignored
SETTINGS = {"face_conf": (float, 0.05, 0.95), "plate_conf": (float, 0.05, 0.95), "weak_conf": (float, 0.05, 0.95),
            "lead": (int, 0, 60), "tail": (int, 0, 60), "max_missed": (int, 0, 60),
            "pad": (float, 0.0, 1.0), "cells": (int, 2, 16)}
EVAL_CONFS = (0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7)


class _Lru(OrderedDict):
    def __init__(self, size: int):
        super().__init__()
        self.size = size

    def put(self, key, value):
        self[key] = value
        self.move_to_end(key)
        while len(self) > self.size:
            self.popitem(last=False)
        return value


@dataclass
class _Video:
    info: VideoInfo
    dst: Path
    det: dcache.Detections | None
    grid: tuple[int, int]
    settings: dict
    labels: list[dict]


def _defaults() -> dict:
    o = Options()
    return {**{k: getattr(o, k) for k in SETTINGS}, "mode": o.mode}


def _data_uri(img: np.ndarray, quality: int = 85) -> str:
    _, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return "data:image/jpeg;base64," + base64.b64encode(buf).decode()


class Session:
    # Attributes are underscored on purpose: pywebview exposes every public attribute to the page.
    def __init__(self, output: Path, models_dir: Path, detectors=None, language: str = "sl",
                 config: Path | None = None):
        self._language, self._config = language, config  # config: where the choice of language is remembered
        self._output, self._models_dir, self._detectors = output, models_dir, detectors
        self._video: _Video | None = None
        self._lock = threading.RLock()  # video state, labels and plan cache
        self._plans, self._frames = _Lru(4), _Lru(6)
        self._decode_slots = threading.Semaphore(4)
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._job: dict = {"running": False}

    def _say(self, key: str, **values) -> str:
        return say(self._language, "m." + key, **values)

    def set_language(self, lang: str) -> None:
        if lang not in languages():
            raise RuntimeError(f"unknown language: {lang}")
        self._language = lang
        if self._config:
            self._config.parent.mkdir(parents=True, exist_ok=True)
            self._config.write_text(json.dumps({"language": lang}))

    # ---- opening ---------------------------------------------------------------------------------------------

    def _dst(self, src: Path, trial: bool) -> Path:
        # A trial has its own files: sharing them would overwrite the cache of a detect pass that took half an hour.
        return self._output / f"{src.stem}{'_poskus' if trial else ''}_anon.mp4"

    def _project_path(self, dst: Path) -> Path:
        return dst.with_name(dst.stem + ".project.json")

    def _load(self, info: VideoInfo, trial: bool) -> _Video:
        dst = self._dst(info.path, trial)
        settings, labels, source = _defaults(), [], None
        project = self._project_path(dst)
        if project.exists():
            try:
                data = json.loads(project.read_text())
                settings.update({k: v for k, v in data["settings"].items() if k in settings})
                labels = data["labels"]
                source = data.get("source")
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                raise RuntimeError(self._say("damaged", path=project)) from e
        det = dcache.load(cache_path(dst))
        # Same name, different video (dashcam folders reuse names): mixing would ruin that video's labels and output.
        if any(m and not dcache.same_source(m, info.path) for m in (source, det and det.meta)):
            raise RuntimeError(self._say("other_video", name=info.path.name))
        if det and (det.meta["version"] != dcache.FORMAT_VERSION or (det.meta["width"], det.meta["height"]) != (
                info.width, info.height) or abs(det.meta["fps"] - info.fps) > 1e-6):
            det = None  # made by an older version that read this video differently
        return _Video(info, dst, det, tuple(det.meta["grid"]) if det else (1, 1), settings, labels)

    def open(self, path: str) -> dict:
        src = Path(path).expanduser()
        if not src.is_file() or src.suffix.lower() not in VIDEO_EXTENSIONS:
            raise RuntimeError(self._say("not_video", name=src.name))
        with self._lock:
            self._refuse_while_running()
            info = probe(src)
            v = self._load(info, trial=False)
            if v.det is None:
                t = self._load(info, trial=True)
                v = t if t.det else v
            self._set(v)
            return self.state()

    def _set(self, v: _Video) -> None:
        self._video = v
        self._plans.clear()
        self._frames.clear()

    def _need(self, detections: bool = True) -> _Video:
        if self._video is None:
            raise RuntimeError(self._say("open_first"))
        if detections and self._video.det is None:
            raise RuntimeError(self._say("detect_first"))
        return self._video

    def state(self) -> dict:
        with self._lock:
            out = {"output": str(self._output.resolve()), "video": None, "defaults": _defaults()}
            if (v := self._video) is None:
                return out
            i = v.info
            full = self._dst(i.path, trial=False)
            out["video"] = {
                "name": i.path.name, "width": i.width, "height": i.height, "fps": i.fps, "duration": i.duration,
                "audio": i.has_audio, "frames": v.det.n_frames if v.det else max(1, round(i.video_duration * i.fps)),
                "start": v.det.meta["start"] if v.det else 0.0, "detected": v.det is not None,
                "trial": v.dst != full, "grid": list(v.grid), "settings": self._clamped(v, v.settings),
                "floors": self._floors(v), "labels": len(v.labels), "rendered": v.dst.exists(),
                "output_name": v.dst.name, "importable": not v.labels and self._legacy(v) is not None}
            return out

    # ---- settings and plan -----------------------------------------------------------------------------------

    def _floors(self, v: _Video) -> dict:
        """Lowest thresholds the stored detections can serve (as the user-facing option values)."""
        if v.det is None:
            return {"face": 0.05, "plate": 0.05}
        shift = self._face_shift(v)
        return {"face": round(v.det.meta["face_floor"] + shift, 3), "plate": round(v.det.meta["plate_floor"], 3)}

    @staticmethod
    def _face_shift(v: _Video) -> float:
        """What to add to a stored face confidence to get the matching `face_conf` option value."""
        return NATIVE_CONF_OFFSET if v.det.meta["backend"] == "native" else 0.0

    def _clamped(self, v: _Video, settings: dict) -> dict:
        out = {**_defaults(), **{k: x for k, x in v.settings.items() if k in SETTINGS or k == "mode"}}
        for k, (typ, lo, hi) in SETTINGS.items():
            x = settings.get(k, out[k])
            if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
                raise RuntimeError(self._say("bad_value", name=k))
            out[k] = typ(min(hi, max(lo, x)))
        out["mode"] = settings.get("mode", out["mode"])
        if out["mode"] not in ("pixelate", "mask"):
            raise RuntimeError(self._say("bad_mode"))
        fl = self._floors(v)  # never ask for less than was stored: that would silently need a new detect pass
        out["face_conf"] = max(out["face_conf"], fl["face"])
        out["plate_conf"] = max(out["plate_conf"], fl["plate"])
        out["weak_conf"] = max(out["weak_conf"], fl["face"], fl["plate"])
        return out

    def _options(self, v: _Video, settings: dict) -> Options:
        o = Options(models_dir=self._models_dir, grid=v.grid, **self._clamped(v, settings))
        if v.det:
            m = v.det.meta
            o.start_seconds, o.limit_seconds, o.detect_every = m["start"], m["limit"], m["detect_every"]
            o.backend, o.plate_backend = m["backend"], m["plate_backend"]
        return o

    def _plan(self, v: _Video, o: Options) -> Plan:
        key = (o.face_conf, o.plate_conf, o.weak_conf, o.lead, o.tail, o.max_missed, o.pad)
        with self._lock:
            if key in self._plans:
                self._plans.move_to_end(key)
                return self._plans[key]
            plan = make_plan(v.det, o)
            add_candidates(v.det, o, plan)
            return self._plans.put(key, plan)

    def _pad(self, v: _Video, o: Options):
        sw, sh, _ = _geometry(v.info, o)
        return lambda b: pad_box(b, o.pad, 4, sw, sh)

    def summary(self, settings: dict) -> dict:
        """Counts and a presence timeline for the current settings; also remembers the settings."""
        with self._lock:
            v = self._need()
            o = self._options(v, settings)
            plan = self._plan(v, o)
            v.settings = self._clamped(v, settings)
            self._save(v)
            n = v.det.n_frames
            bins = min(TIMELINE_BINS, n)
            line = {k: [0] * bins for k in KINDS}
            boxes = dict.fromkeys(KINDS, 0)
            for f, fbs in enumerate(plan.frames):
                b = f * bins // n
                for fb in fbs:
                    boxes[fb.kind] += 1
                    line[fb.kind][b] = 1
            count = lambda ts: {k: sum(1 for t in ts if t.kind == k) for k in KINDS}  # noqa: E731
            return {"tracks": count([t for t in plan.tracks if not t.dropped]), "candidates": count(plan.candidates),
                    "boxes": boxes, "timeline": line, "settings": v.settings}

    # ---- pictures --------------------------------------------------------------------------------------------

    def _frame(self, v: _Video, n: int) -> np.ndarray:
        with self._lock:
            if n in self._frames:
                self._frames.move_to_end(n)
                return self._frames[n]
        with self._decode_slots:
            img = grab_frame(v.info, n, v.det.meta["start"] if v.det else 0.0)
        with self._lock:
            return self._frames.put(n, img) if v is self._video else img

    def frame(self, n: int, settings: dict, original: bool = False) -> dict:
        v = self._need(detections=False)
        total = v.det.n_frames if v.det else max(1, round(v.info.video_duration * v.info.fps))
        n = min(max(0, int(n)), total - 1)
        img = self._frame(v, n)
        boxes = []
        if v.det:
            o = self._options(v, settings)
            plan, pad = self._plan(v, o), self._pad(v, o)
            _, _, streams = _geometry(v.info, o)
            img = img.copy()
            for cand, fbs in ((False, plan.frames[n]), (True, plan.cand_frames[n])):
                for fb in fbs:
                    sx, sy = streams[fb.stream]
                    p = pad(fb.box)
                    px = (p[0] + sx, p[1] + sy, p[2] + sx, p[3] + sy)
                    if not cand and not original:
                        obscure(img, px, o.mode, o.cells)
                    boxes.append({"kind": fb.kind, "conf": round(float(fb.conf), 2), "held": bool(fb.missed),
                                  "cand": cand, "x": px[0] / v.info.width, "y": px[1] / v.info.height,
                                  "w": (px[2] - px[0]) / v.info.width, "h": (px[3] - px[1]) / v.info.height})
        if img.shape[1] > PREVIEW_WIDTH:
            k = PREVIEW_WIDTH / img.shape[1]
            img = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        return {"n": n, "img": _data_uri(img), "boxes": boxes}

    def crop(self, frame: int, stream: int, box: list) -> dict:
        """The original pixels around a detection, with enough context to recognise what it is."""
        v = self._need()
        sw, sh, streams = _geometry(v.info, self._options(v, {}))
        x1, y1, x2, y2 = (float(b) for b in box)
        half = max(60.0, 1.6 * max(x2 - x1, y2 - y1))
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        a, b = max(0, int(cx - half)), max(0, int(cy - half * 0.75))
        c, e = min(sw, int(cx + half)), min(sh, int(cy + half * 0.75))
        sx, sy = streams[int(stream)]
        img = self._frame(v, min(max(0, int(frame)), v.det.n_frames - 1))[sy + b:sy + e, sx + a:sx + c]
        if not img.size:
            raise RuntimeError(self._say("bad_crop"))
        k = 480 / img.shape[1]
        img = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA)
        w, h = c - a, e - b
        return {"img": _data_uri(img), "x": (x1 - a) / w, "y": (y1 - b) / h, "w": (x2 - x1) / w, "h": (y2 - y1) / h}

    # ---- labels ----------------------------------------------------------------------------------------------

    @staticmethod
    def _index(labels: list[dict]) -> dict:
        idx: dict = {}
        for lab in labels:
            idx.setdefault((lab["kind"], lab["stream"], lab["frame"]), []).append(lab)
        return idx

    @staticmethod
    def _in_track(t: TrackRec, idx: dict) -> list[dict]:
        return [lab for f, b in zip(t.frames, t.boxes) for lab in idx.get((t.kind, t.stream, f), ())
                if iou(b, lab["box"]) > 0.7]

    @staticmethod
    def _anchor(t: TrackRec) -> dict:
        i = int(np.argmax(t.confs))
        return {"kind": t.kind, "stream": t.stream, "frame": int(t.frames[i]),
                "box": [round(float(x), 2) for x in t.boxes[i]]}

    def cards(self, settings: dict) -> list[dict]:
        """Every track to judge, in a fixed pseudo-random order so that labelling just the first N is a fair sample."""
        with self._lock:
            v = self._need()
            plan = self._plan(v, self._options(v, settings))
            idx = self._index(v.labels)
            out = []
            for cand, tracks in ((False, plan.tracks), (True, plan.candidates)):
                for t in tracks:
                    if t.dropped:
                        continue
                    a = self._anchor(t)
                    marks = [lab["ok"] for lab in self._in_track(t, idx)]
                    order = hashlib.md5(json.dumps([a["kind"], a["stream"], a["frame"], a["box"]]).encode()).hexdigest()
                    out.append({**a, "cand": cand, "conf": round(float(max(t.confs)), 2), "detected": len(t.frames),
                                "label": None if not marks else any(marks), "order": order})
            return sorted(out, key=lambda c: c["order"])

    def label(self, settings: dict, card: dict, ok: bool | None) -> int:
        """Set (True = a real face/plate, False = not one) or clear (None) the label of a card's whole track."""
        with self._lock:
            v = self._need()
            plan = self._plan(v, self._options(v, settings))
            anchor = {"kind": card["kind"], "stream": card["stream"], "frame": card["frame"], "box": card["box"]}
            probe_idx = self._index([anchor])
            drop = [anchor]
            for t in plan.candidates if card.get("cand") else plan.tracks:
                if t.kind == anchor["kind"] and t.stream == anchor["stream"] and self._in_track(t, probe_idx):
                    drop += self._in_track(t, self._index(v.labels))
                    break
            place = lambda a: (a["kind"], a["stream"], a["frame"], tuple(a["box"]))  # noqa: E731
            gone = {place(a) for a in drop}
            v.labels = [lab for lab in v.labels if place(lab) not in gone]
            if ok is not None:
                v.labels.append({**anchor, "ok": bool(ok)})
            self._save(v)
            return len(v.labels)

    def _save(self, v: _Video) -> None:
        path = self._project_path(v.dst)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        st = v.info.path.stat()
        tmp.write_text(json.dumps({"version": 1, "video": v.info.path.name,
                                   "source": {"src_size": st.st_size, "src_mtime_ns": st.st_mtime_ns}, "settings": v.settings,
                                   "labels": v.labels}, indent=1))
        os.replace(tmp, path)

    def _legacy(self, v: _Video) -> tuple[Path, Path] | None:
        d = v.dst.with_name(v.dst.stem + "_report")
        rep, lab = d / "report.json", d / f"{v.dst.stem}_labels.json"
        return (rep, lab) if v.det and rep.exists() and lab.exists() else None

    def import_labels(self) -> dict:
        """Take over labels made in the HTML review. Their ids only mean something for the settings of that report,
        which it does not record, so the settings are inferred and every labelled track is checked against it."""
        with self._lock:
            v = self._need()
            found = self._legacy(v)
            if not found:
                raise RuntimeError(self._say("no_export"))
            rep, labels = (json.loads(p.read_text()) for p in found)
            rows = {r["key"]: r for r in rep["tracks"] + rep.get("candidates", [])}
            guess = {}
            for kind in KINDS:
                confs = [r["max_conf"] for r in rep["tracks"] if r["kind"] == kind]
                shift = self._face_shift(v) if kind == "face" else 0.0
                base = math.floor(min(confs) * 100 + 1e-6) / 100 + shift if confs else v.settings[f"{kind}_conf"]
                guess[kind] = (base, base - 0.01)  # the report rounds, so the weakest track may sit just below
            for face, plate in itertools.product(guess["face"], guess["plate"]):
                o = self._options(v, {"face_conf": face, "plate_conf": plate, "max_missed": Options().max_missed})
                new = self._convert(v, o, labels["labels"], rows)
                if new is not None:
                    break
            else:
                raise RuntimeError(self._say("mismatch"))
            have = self._index(v.labels)
            new = [a for a in new if not any(iou(np.array(a["box"]), b["box"]) > 0.7
                                             for b in have.get((a["kind"], a["stream"], a["frame"]), ()))]
            v.labels += new
            v.settings = self._clamped(v, {**v.settings, "face_conf": o.face_conf, "plate_conf": o.plate_conf})
            self._save(v)
            return {"imported": len(new), "state": self.state()}

    def _convert(self, v: _Video, o: Options, labels: dict, rows: dict) -> list[dict] | None:
        """Report labels as anchors, or None if any labelled track differs from its report row at these settings."""
        tracks = {f"{t.kind}:{t.stream}:{t.id}": t for t in make_plan(v.det, o).tracks}
        tracks |= {f"cand:{t.kind}:{t.stream}:{t.id}": t for t in candidate_tracks(v.det, o)}
        out = []
        for key, val in labels.items():
            t, r = tracks.get(key), rows.get(key)
            if not t or not r or len(t.frames) != r["detected_frames"] or abs(max(t.confs) - r["max_conf"]) > 0.0011:
                return None
            out.append({**self._anchor(t), "ok": val == "true"})
        return out

    def evaluate(self, settings: dict) -> dict:
        """Re-plan at a range of thresholds and look whether each labelled spot would be hidden."""
        with self._lock:
            v = self._need()
            labels = list(v.labels)
        base = self._clamped(v, settings)
        floors = self._floors(v)
        out = {k: [] for k in KINDS}
        confs = {k: sorted({c for c in EVAL_CONFS if c >= floors[k]} | {round(base[f"{k}_conf"], 2)}) for k in KINDS}
        for i in range(max(len(c) for c in confs.values())):
            pick = {k: confs[k][min(i, len(confs[k]) - 1)] for k in KINDS}
            o = self._options(v, {**base, "face_conf": pick["face"], "plate_conf": pick["plate"]})
            plan, pad = make_plan(v.det, o), self._pad(v, o)
            for k in KINDS:
                if i >= len(confs[k]):
                    continue
                hidden = {True: 0, False: 0}
                for lab in labels:
                    if lab["kind"] == k:
                        # own kind only, so that the other kind's threshold does not blur the comparison
                        fbs = [fb for fb in plan.frames[lab["frame"]] if fb.kind == k]
                        hidden[lab["ok"]] += is_hidden(np.array(lab["box"]), lab["stream"], fbs, pad)
                out[k].append({"conf": pick[k], "real": hidden[True], "false": hidden[False],
                               "boxes": sum(1 for f in plan.frames for fb in f if fb.kind == k),
                               "current": abs(pick[k] - base[f"{k}_conf"]) < 0.005})
        total = {k: {str(ok).lower(): sum(1 for x in labels if x["kind"] == k and x["ok"] is ok) for ok in (True, False)}
                 for k in KINDS}
        return {"rows": out, "total": total}

    # ---- jobs ------------------------------------------------------------------------------------------------

    def _refuse_while_running(self) -> None:
        if self._thread and self._thread.is_alive():
            raise RuntimeError(self._say("busy"))

    def _run(self, what: str, total: int, work) -> None:
        self._cancel.clear()
        self._job = {"running": True, "what": what, "stage": what, "done": 0, "total": total, "started": time.time(),
                     "error": None, "cancelled": False, "result": None}
        job = self._job

        def progress(stage, done):
            job["stage"], job["done"] = stage, done
            if done == 1:
                job["started"] = time.time()  # model loading is not part of the rate

        def main():
            awake = None
            try:
                if shutil.which("caffeinate"):
                    awake = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
                job["result"] = work(progress)
            except Cancelled:
                job["cancelled"] = True
            except Exception as e:  # noqa: BLE001 - shown in the window
                job["error"] = str(e) or type(e).__name__
            finally:
                if awake:
                    awake.terminate()
                    awake.wait()
                job["running"] = False

        self._thread = threading.Thread(target=main, daemon=True)
        self._thread.start()

    def job(self) -> dict:
        j = dict(self._job)
        if j.get("running") and j["done"] > 5:
            j["fps"] = j["done"] / max(1e-6, time.time() - j["started"])
            j["eta"] = max(0.0, (j["total"] - j["done"]) / j["fps"])
        return j

    def cancel(self) -> None:
        self._cancel.set()

    def start_detect(self, settings: dict, grid: list, trial: dict | None = None, confirmed: bool = False) -> dict:
        with self._lock:
            self._refuse_while_running()
            v = self._need(detections=False)
            cols, rows = int(grid[0]), int(grid[1])
            if not (1 <= cols <= 4 and 1 <= rows <= 4):
                raise RuntimeError(self._say("bad_grid"))
            i = v.info
            new = self._load(i, trial=trial is not None)
            if new.det and not confirmed:
                return {"confirm": self._say("ask_detect", n=new.det.n_frames)}
            if not self._project_path(new.dst).exists():
                new.settings = dict(v.settings)  # carry what was tuned on a trial over to the full video
            o = Options(models_dir=self._models_dir, grid=(cols, rows), redetect=True)
            if trial is not None:
                o.start_seconds = min(max(0.0, float(trial["start"])), max(0.0, i.duration - 1))
                o.limit_seconds = max(1.0, float(trial["limit"]))
            seconds = min(o.limit_seconds or i.video_duration, i.video_duration - o.start_seconds)
            new.dst.parent.mkdir(parents=True, exist_ok=True)

            def work(progress):
                d, _ = get_detections(i.path, new.dst, i, o, self._detectors or (lambda: build_detectors(o)),
                                      progress, self._cancel)
                with self._lock:
                    new.det, new.grid = d, o.grid
                    self._set(new)
                return {"kind": "detect", "frames": d.n_frames,
                        "missing": missing_seconds(i, d.n_frames, o.start_seconds, o.limit_seconds)}

            self._run("detect", max(1, round(seconds * i.fps)), work)
            return {"started": True}

    def start_render(self, settings: dict, confirmed: bool = False) -> dict:
        with self._lock:
            self._refuse_while_running()
            v = self._need()
            o = self._options(v, settings)
            why = dcache.reusable(v.det.meta, _meta(v.info.path, v.info, o))
            if why:
                raise RuntimeError(self._say("stale", why=why))
            if v.dst.exists() and not confirmed:
                return {"confirm": self._say("ask_render", name=v.dst.name)}
            seconds = v.det.n_frames / v.info.fps
            need = (v.info.bit_rate or 15_000_000) / 8 * seconds * 1.2
            if shutil.disk_usage(v.dst.parent).free < need:
                raise RuntimeError(self._say("disk", gb=f"{need / 1e9:.1f}"))

            def no_models():
                raise RuntimeError(self._say("changed"))

            def work(progress):
                r = anonymize(v.info.path, v.dst, v.info, o, no_models, progress, self._cancel)
                return {"kind": "render", "frames": r["frames"], "name": v.dst.name,
                        "missing": r["missing_seconds"]}

            self._run("render", v.det.n_frames, work)
            return {"started": True}

    def reveal(self) -> None:
        v = self._need(detections=False)
        subprocess.run(["open", "-R", str(v.dst)] if v.dst.exists() else ["open", str(v.dst.parent)], check=False)

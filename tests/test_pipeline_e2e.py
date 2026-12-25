import functools
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import cv2
import numpy as np
import pytest

from video_anonymizer import cli
from video_anonymizer.media import probe
from video_anonymizer import detections as dcache
from video_anonymizer.pipeline import Options, _meta, anonymize


@functools.cache
def have_hevc_vt():
    """Encodes a few frames: a virtual machine can list the encoder and still have no hardware behind it.

    SKIP_VIDEOTOOLBOX=1 is for GitHub's virtual Macs, where this short trial passes but longer runs hang for good."""
    if os.environ.get("SKIP_VIDEOTOOLBOX") or not shutil.which("ffmpeg"):
        return False
    return subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=duration=0.3:size=320x240:rate=10",
                           "-c:v", "hevc_videotoolbox", "-pix_fmt", "yuv420p", "-f", "null", "-"],
                          capture_output=True).returncode == 0


pytestmark = pytest.mark.skipif(not have_hevc_vt(), reason="needs ffmpeg with a working hevc_videotoolbox (macOS)")


class FakeFace:
    w, h = 320, 240

    def __call__(self, img):
        return []


class FixedPlate:
    """Always 'detects' one box, in window coordinates."""

    def __call__(self, img):
        return [(40, 60, 140, 110, 0.9)]


class Boom:
    """Fails midway, after the encoder has already started writing the .part file."""

    def __init__(self, after=24):
        self.calls, self.after = 0, after

    def __call__(self, img):
        self.calls += 1
        if self.calls > self.after:
            raise RuntimeError("detector exploded")
        return []


@pytest.fixture
def clip(tmp_path):
    src = tmp_path / "in.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=duration=3:size=320x240:rate=10",
                    "-f", "lavfi", "-i", "sine=d=3", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(src)], check=True)
    return src


def frame_of(path: Path, tmp_path: Path, index: int = 0):
    png = tmp_path / f"f{index}.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vf", f"select=eq(n\\,{index})", "-fps_mode", "passthrough",
                    "-frames:v", "1", str(png)], check=True)
    return cv2.imread(str(png))


def test_success_writes_final_file_only_and_obscures_the_box(clip, tmp_path):
    dst = tmp_path / "out" / "in_anon.mp4"
    dst.parent.mkdir()
    res = anonymize(clip, dst, probe(clip), Options(), {"face": FakeFace(), "plate": FixedPlate()})
    assert res["frames"] == 30
    assert dst.exists() and not dst.with_name(dst.name + ".part").exists()
    info = probe(dst)
    assert (info.width, info.height, info.has_audio) == (320, 240, True)
    out, orig = frame_of(dst, tmp_path), frame_of(clip, tmp_path)
    inside = (slice(70, 100), slice(50, 130))  # well inside the padded box, so surely pixelated
    assert out[inside].std() < orig[inside].std()  # pixelation flattens the detail
    assert np.abs(out[200:, :40].astype(int) - orig[200:, :40].astype(int)).mean() < 12  # elsewhere only codec noise


def test_source_metadata_and_chapters_do_not_reach_the_output(clip, tmp_path):
    meta = tmp_path / "meta.txt"
    meta.write_text(";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=1000\ntitle=SECRET\n"
                    "[CHAPTER]\nTIMEBASE=1/1000\nSTART=1000\nEND=3000\ntitle=SECRET\n")
    src, dst = tmp_path / "tagged.mov", tmp_path / "tagged_anon.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(clip), "-i", str(meta), "-map", "0", "-c", "copy", "-map_chapters", "1",
                    "-metadata", "title=SECRET", "-metadata", "location=+46.0500+014.5000/", "-metadata", "make=SECRET",
                    "-metadata", "creation_time=2020-02-03T04:05:06Z", "-metadata:s:v", "handler_name=SECRET",
                    "-metadata:s:a", "handler_name=SECRET", "-movflags", "use_metadata_tags", str(src)], check=True)

    def read(path):
        return json.loads(subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_format", "-show_streams",
                                          "-show_chapters", str(path)], capture_output=True, text=True, check=True).stdout)

    before = read(src)
    assert len(before["chapters"]) == 2 and "2020-02-03" in str(before) and "+46.05" in str(before)  # the source really has it
    anonymize(src, dst, probe(src), Options(), {"face": FakeFace(), "plate": FixedPlate()})
    after = read(dst)
    assert after["chapters"] == []
    assert [s["codec_type"] for s in after["streams"]] == ["video", "audio"]  # no leftover chapter or data tracks
    assert set(after["format"]["tags"]) <= {"major_brand", "minor_version", "compatible_brands", "encoder"}
    for stream in after["streams"]:
        assert set(stream["tags"]) <= {"language", "handler_name", "vendor_id", "encoder"}
    for secret in ("SECRET", "2020-02-03", "+46.05"):
        assert secret not in str(after).replace(str(dst), "")
    assert b"SECRET" not in dst.read_bytes() and b"+46.05" not in dst.read_bytes()


def test_failure_leaves_no_partial_or_final_file(clip, tmp_path):
    dst = tmp_path / "in_anon.mp4"
    with pytest.raises(RuntimeError, match="exploded"):
        anonymize(clip, dst, probe(clip), Options(), {"face": FakeFace(), "plate": Boom()})  # fails mid-run
    assert not dst.exists() and not dst.with_name(dst.name + ".part").exists()


def test_cli_skips_existing_output_unless_overwrite(clip, tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    (out / "in_anon.mp4").write_bytes(b"old")
    calls = []
    monkeypatch.setattr("video_anonymizer.pipeline.build_detectors", lambda o: {"face": FakeFace(), "plate": FixedPlate()})
    real = anonymize
    monkeypatch.setattr("video_anonymizer.pipeline.anonymize", lambda *a, **k: calls.append(a[1]) or real(*a, **k))
    assert cli.main(["run", str(clip), "-o", str(out)]) == 0
    assert calls == [] and (out / "in_anon.mp4").read_bytes() == b"old"
    assert cli.main(["run", str(clip), "-o", str(out), "--overwrite"]) == 0
    assert len(calls) == 1 and (out / "in_anon.mp4").stat().st_size > 3


def test_cli_batch_continues_after_a_failing_video(clip, tmp_path, monkeypatch, capsys):
    folder = tmp_path / "in"
    folder.mkdir()
    shutil.copy(clip, folder / "good.mp4")
    (folder / "bad.mp4").write_bytes(b"not a video")  # sorted first; ffprobe fails on it
    out = tmp_path / "out"
    monkeypatch.setattr("video_anonymizer.pipeline.build_detectors", lambda o: {"face": FakeFace(), "plate": FixedPlate()})
    assert cli.main(["run", str(folder), "-o", str(out)]) == 1  # non-zero because one failed
    assert (out / "good_anon.mp4").exists() and not (out / "bad_anon.mp4").exists()
    assert "bad.mp4: FAILED" in capsys.readouterr().err


def test_review_dir_requires_report(clip, tmp_path):
    with pytest.raises(SystemExit):
        cli.main(["run", str(clip), "-o", str(tmp_path / "o"), "--review-dir", str(tmp_path / "r")])


class DelayedPlate:
    """Only starts finding the plate on call `start`+1, like a detector that notices a target a few frames late."""

    def __init__(self, start=3):
        self.calls, self.start, self.lock = 0, start, threading.Lock()

    def __call__(self, img):
        with self.lock:
            self.calls += 1
            n = self.calls
        return [(40, 60, 140, 110, 0.9)] if n > self.start else []


class Counting(FixedPlate):
    def __init__(self):
        self.calls = 0

    def __call__(self, img):
        self.calls += 1
        return super().__call__(img)


def test_frames_before_the_first_detection_are_obscured_too(clip, tmp_path):
    dst = tmp_path / "late_anon.mp4"
    anonymize(clip, dst, probe(clip), Options(mode="mask", lead=5), {"face": FakeFace(), "plate": DelayedPlate(start=3)})
    assert frame_of(dst, tmp_path)[75:95, 60:120].max() < 40  # frame 0 is blacked out although first detected ~frame 3


def test_second_run_reuses_cached_detections_and_rerenders_with_new_options(clip, tmp_path):
    dst = tmp_path / "o_anon.mp4"
    plate = Counting()
    r1 = anonymize(clip, dst, probe(clip), Options(), {"face": FakeFace(), "plate": plate})
    calls = plate.calls
    assert calls == 30 and not r1["detections_reused"] and dst.with_name("o_anon.detections.npz").exists()

    def no_models():
        raise AssertionError("models must not be loaded when the cache is reusable")

    r2 = anonymize(clip, dst, probe(clip), Options(mode="mask", pad=0.5), no_models)
    assert r2["detections_reused"] and plate.calls == calls
    assert frame_of(dst, tmp_path)[75:95, 60:120].max() < 40  # the new mask mode took effect (black)

    anonymize(clip, dst, probe(clip), Options(detect_every=3), {"face": FakeFace(), "plate": plate})  # settings changed
    assert plate.calls == calls + 10
    anonymize(clip, dst, probe(clip), Options(redetect=True), {"face": FakeFace(), "plate": plate})
    assert plate.calls == calls + 10 + 30


def test_render_failure_cleans_up_but_keeps_the_detections(clip, tmp_path, monkeypatch):
    dst = tmp_path / "f_anon.mp4"
    n = {"calls": 0}
    real = pipeline_obscure()

    def flaky(*a, **k):
        n["calls"] += 1
        if n["calls"] > 20:
            raise RuntimeError("render exploded")
        return real(*a, **k)

    monkeypatch.setattr("video_anonymizer.pipeline.obscure", flaky)
    with pytest.raises(RuntimeError, match="render exploded"):
        anonymize(clip, dst, probe(clip), Options(), {"face": FakeFace(), "plate": FixedPlate()})
    assert not dst.exists() and not dst.with_name(dst.name + ".part").exists()
    assert dst.with_name("f_anon.detections.npz").exists()  # the expensive pass is not lost


def pipeline_obscure():
    from video_anonymizer.obscure import obscure
    return obscure


def test_frame_count_mismatch_refuses_to_write_an_unobscured_tail(clip, tmp_path):
    dst = tmp_path / "m_anon.mp4"
    info, o = probe(clip), Options()
    anonymize(clip, dst, info, o, {"face": FakeFace(), "plate": FixedPlate()})
    cache = dst.with_name("m_anon.detections.npz")
    d = dcache.load(cache)
    d.boxes = {k: a[a[:, 0] < 25] for k, a in d.boxes.items()}
    d.n_frames = 25  # pretend detection saw fewer frames than the render pass will decode
    dcache.save(cache, d)
    dst.unlink()
    with pytest.raises(RuntimeError, match="frame count mismatch"):
        anonymize(clip, dst, info, o, None)
    assert not dst.exists() and not dst.with_name(dst.name + ".part").exists()


class WeakThenStrongPlate:
    """Weak detections (conf 0.15) on calls 4-12, strong ones (0.9) from call 13: a plate the detector 'half sees'."""

    def __init__(self):
        self.calls, self.lock = 0, threading.Lock()

    def __call__(self, img):
        with self.lock:
            self.calls += 1
            n = self.calls
        if n >= 13:
            return [(40, 60, 140, 110, 0.9)]
        return [(40, 60, 140, 110, 0.15)] if n >= 4 else []


def test_weak_detections_extend_the_track_backwards_but_blind_lead_stays_short(clip, tmp_path):
    dst = tmp_path / "w_anon.mp4"
    res = anonymize(clip, dst, probe(clip), Options(mode="mask", lead=0),
                    {"face": FakeFace(), "plate": WeakThenStrongPlate()})
    assert res["weak_support"]["tracks"] == 1 and res["weak_support"]["before"] >= 6
    assert frame_of(dst, tmp_path, 8)[75:95, 60:120].max() < 40  # only weak evidence there: obscured
    assert frame_of(dst, tmp_path, 0)[75:95, 60:120].max() > 100  # no evidence, lead=0: untouched


def test_weak_conf_at_or_above_the_threshold_disables_weak_evidence(clip, tmp_path):
    dst = tmp_path / "x_anon.mp4"
    res = anonymize(clip, dst, probe(clip), Options(mode="mask", lead=0, weak_conf=0.25),
                    {"face": FakeFace(), "plate": WeakThenStrongPlate()})
    assert res["weak_support"]["tracks"] == 0
    assert frame_of(dst, tmp_path, 8)[75:95, 60:120].max() > 100  # the weak detections were not used


class StrongThenWeakPlate:
    """Strong detections on calls 1-12, then weak (0.15) ones on calls 13-21: a plate the detector gradually loses."""

    def __init__(self):
        self.calls, self.lock = 0, threading.Lock()

    def __call__(self, img):
        with self.lock:
            self.calls += 1
            n = self.calls
        if n <= 12:
            return [(40, 60, 140, 110, 0.9)]
        return [(40, 60, 140, 110, 0.15)] if n <= 21 else []


def test_weak_detections_extend_the_tail_but_blind_tail_stays_short(clip, tmp_path):
    dst = tmp_path / "t_anon.mp4"
    res = anonymize(clip, dst, probe(clip), Options(mode="mask", lead=0, tail=0),
                    {"face": FakeFace(), "plate": StrongThenWeakPlate()})
    assert res["weak_support"]["after"] >= 6 and res["weak_support"]["before"] == 0
    assert frame_of(dst, tmp_path, 16)[75:95, 60:120].max() < 40  # only weak evidence there: obscured
    assert frame_of(dst, tmp_path, 28)[75:95, 60:120].max() > 100  # no evidence, tail=0: untouched


class StrongPlusWeakElsewhere:
    """One strong plate box, plus a constant 0.3-confidence box in another spot (a below-threshold candidate)."""

    def __call__(self, img):
        return [(40, 60, 140, 110, 0.9), (200, 150, 260, 190, 0.3)]


def test_review_shows_uncovered_below_threshold_candidates_without_obscuring_them(clip, tmp_path):
    import json

    dst = tmp_path / "c_anon.mp4"
    o = Options(mode="mask", plate_conf=0.6, report_dir=tmp_path / "rep", review_dir=tmp_path / "priv")
    anonymize(clip, dst, probe(clip), o, {"face": FakeFace(), "plate": StrongPlusWeakElsewhere()})
    rep = json.loads((tmp_path / "rep" / "c_anon_report" / "report.json").read_text())
    assert len(rep["tracks"]) == 1 and len(rep["candidates"]) == 1
    cand = rep["candidates"][0]
    assert cand["key"].startswith("cand:plate:") and cand["detected_frames"] == 30 and cand["max_conf"] == 0.3
    html = (tmp_path / "priv" / "c_anon_review_PRIVATE" / "review_UNBLURRED.html").read_text()
    assert cand["key"] in html
    assert frame_of(dst, tmp_path)[75:95, 60:120].max() < 40  # the strong plate is obscured ...
    assert frame_of(dst, tmp_path)[160:180, 210:250].max() > 100  # ... the candidate region is left as it was


def test_candidates_are_skipped_without_review_dir(clip, tmp_path):
    import json

    dst = tmp_path / "d_anon.mp4"
    o = Options(plate_conf=0.6, report_dir=tmp_path / "rep")
    anonymize(clip, dst, probe(clip), o, {"face": FakeFace(), "plate": StrongPlusWeakElsewhere()})
    rep = json.loads((tmp_path / "rep" / "d_anon_report" / "report.json").read_text())
    assert rep["candidates"] == []

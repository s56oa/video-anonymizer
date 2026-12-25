import json
import time

import numpy as np
import pytest

from test_pipeline_e2e import FakeFace, clip, have_hevc_vt  # noqa: F401 - clip is a fixture
from video_anonymizer.gui.session import Session
from video_anonymizer.media import grab_frame, probe
from video_anonymizer.pipeline import Options, _decode_cmd, FrameReader

pytestmark = pytest.mark.skipif(not have_hevc_vt(), reason="needs ffmpeg with a working hevc_videotoolbox (macOS)")

STRONG, WEAK = (40, 60, 140, 110, 0.9), (200, 150, 260, 190, 0.3)


class Plates:
    """A strong box and a weak one elsewhere on every frame; optionally slow, to have time to cancel."""

    def __init__(self, delay=0.0):
        self.delay = delay

    def __call__(self, img):
        time.sleep(self.delay)
        return [STRONG, WEAK]


def session(tmp_path, delay=0.0):
    return Session(tmp_path / "out", tmp_path, {"face": FakeFace(), "plate": Plates(delay)})


def finish(s):
    s._thread.join(30)
    j = s.job()
    assert not j["running"]
    return j


def detected(tmp_path, clip, **settings):  # noqa: F811
    s = session(tmp_path)
    st = s.open(str(clip))
    assert not st["video"]["detected"]
    s.start_detect({}, [1, 1])
    assert finish(s)["error"] is None
    v = s.state()["video"]
    return s, {**v["settings"], "plate_conf": 0.6, **settings}


def test_everything_the_page_receives_is_json(tmp_path, clip):  # noqa: F811
    s, st = detected(tmp_path, clip)
    json.dumps([s.state(), s.summary(st), s.cards(st), s.frame(3, st), s.evaluate(st), s.job(),
                s.crop(3, 0, s.cards(st)[0]["box"])])


def test_grab_frame_matches_sequential_decoding(clip):  # noqa: F811
    info = probe(clip)
    reader = FrameReader(_decode_cmd(clip, Options()), info.width, info.height)
    frames = list(reader)
    reader.close()
    for n in (0, 1, 13, 29):
        got = grab_frame(info, n)
        diffs = [np.abs(got.astype(int) - f.astype(int)).mean() for f in frames]
        assert int(np.argmin(diffs)) == n


def test_preview_obscures_like_the_render_and_original_does_not(tmp_path, clip):  # noqa: F811
    s, st = detected(tmp_path, clip, mode="mask")
    anon, orig = s.frame(5, st), s.frame(5, st, True)
    assert anon["img"] != orig["img"]
    assert [b["cand"] for b in anon["boxes"]] == [False, True]  # the weak box is shown as a candidate only
    assert s.summary(st)["tracks"] == {"face": 0, "plate": 1}
    assert s.summary(st)["candidates"] == {"face": 0, "plate": 1}


def test_labels_survive_threshold_changes_and_reopening(tmp_path, clip):  # noqa: F811
    s, st = detected(tmp_path, clip)
    cand = next(c for c in s.cards(st) if c["cand"])
    assert s.label(st, cand, True) == 1
    lower = {**st, "plate_conf": 0.25}  # the candidate becomes a normal track with another id
    again = [c for c in s.cards(lower) if c["label"] is not None]
    assert len(again) == 1 and not again[0]["cand"] and again[0]["label"] is True
    s2 = session(tmp_path)
    assert s2.open(str(clip))["video"]["labels"] == 1
    assert s2.label(lower, again[0], False) == 1  # relabelling replaces, it does not add
    assert s2.label(lower, again[0], None) == 0


def test_evaluate_replans_and_counts_hidden_labels(tmp_path, clip):  # noqa: F811
    s, st = detected(tmp_path, clip)
    for c in s.cards(st):
        s.label(st, c, True)
    r = s.evaluate(st)
    assert r["total"]["plate"] == {"true": 2, "false": 0}
    real = {row["conf"]: row["real"] for row in r["rows"]["plate"]}
    assert real[0.25] == 2 and real[0.6] == 1  # only the lower threshold also hides the weak plate
    assert [row["conf"] for row in r["rows"]["plate"] if row["current"]] == [0.6]


def test_render_asks_before_replacing_and_never_detects(tmp_path, clip):  # noqa: F811
    s, st = detected(tmp_path, clip)
    s._detectors = {"face": None, "plate": None}  # would crash if a render ran the detectors
    assert s.start_render(st) == {"started": True}
    assert finish(s)["result"]["frames"] == 30
    dst = tmp_path / "out" / "in_anon.mp4"
    before = dst.read_bytes()
    assert "confirm" in s.start_render(st) and dst.read_bytes() == before


def test_trial_does_not_touch_the_full_detections(tmp_path, clip):  # noqa: F811
    s, st = detected(tmp_path, clip)
    full = tmp_path / "out" / "in_anon.detections.npz"
    before = full.read_bytes()
    s.start_detect(st, [1, 1], {"start": 1, "limit": 1})
    assert finish(s)["error"] is None
    v = s.state()["video"]
    assert v["trial"] and v["frames"] == 10 and v["start"] == 1 and full.read_bytes() == before
    assert not s.open(str(clip))["video"]["trial"]  # reopening prefers the full detections


def test_redetect_asks_and_cancel_keeps_the_old_detections(tmp_path, clip):  # noqa: F811
    s, st = detected(tmp_path, clip)
    full = tmp_path / "out" / "in_anon.detections.npz"
    before = full.read_bytes()
    assert "confirm" in s.start_detect(st, [1, 1])
    s._detectors = {"face": FakeFace(), "plate": Plates(delay=0.5)}
    s.start_detect(st, [1, 1], None, True)
    with pytest.raises(RuntimeError, match="teče"):
        s.start_render(st)
    s.cancel()
    assert finish(s)["cancelled"] and full.read_bytes() == before
    assert s.state()["video"]["detected"]


def test_cancelled_render_leaves_no_files(tmp_path, clip, monkeypatch):  # noqa: F811
    s, st = detected(tmp_path, clip)
    from video_anonymizer import pipeline
    real = pipeline.obscure
    monkeypatch.setattr(pipeline, "obscure", lambda *a, **k: (time.sleep(0.05), real(*a, **k)))
    s.start_render(st)
    time.sleep(0.4)
    s.cancel()
    assert finish(s)["cancelled"]
    assert [p.name for p in (tmp_path / "out").glob("*.mp4*")] == []


def test_settings_are_clamped_to_what_was_stored(tmp_path, clip):  # noqa: F811
    s, st = detected(tmp_path, clip)
    got = s.summary({**st, "face_conf": 0.01, "plate_conf": 0.0, "weak_conf": 0.0, "lead": 999})["settings"]
    assert (got["face_conf"], got["plate_conf"], got["weak_conf"], got["lead"]) == (0.1, 0.1, 0.1, 60)
    with pytest.raises(RuntimeError):
        s.summary({**st, "lead": "x"})


def test_damaged_label_file_is_reported_not_overwritten(tmp_path, clip):  # noqa: F811
    s, st = detected(tmp_path, clip)
    s.summary(st)
    path = tmp_path / "out" / "in_anon.project.json"
    path.write_text("{broken")
    with pytest.raises(RuntimeError, match="poškodovana"):
        session(tmp_path).open(str(clip))
    assert path.read_text() == "{broken"


def test_import_of_html_review_labels_checks_them_against_the_detections(tmp_path, clip):  # noqa: F811
    s, st = detected(tmp_path, clip)
    rep_dir = tmp_path / "out" / "in_anon_report"
    rep_dir.mkdir()
    row = dict(stream=0, id=0, detected_frames=30)
    report = {"tracks": [dict(row, key="plate:0:0", kind="plate", max_conf=0.9)],
              "candidates": [dict(row, key="cand:plate:0:0", kind="plate", max_conf=0.3)]}
    labels = {"labels": {"plate:0:0": "true", "cand:plate:0:0": "false"}}
    (rep_dir / "report.json").write_text(json.dumps(report))
    (rep_dir / "in_anon_labels.json").write_text(json.dumps(labels))
    assert s.state()["video"]["importable"]
    assert s.import_labels()["imported"] == 2
    assert sorted((x["frame"] >= 0, x["ok"]) for x in s._video.labels) == [(True, False), (True, True)]
    assert s.import_labels()["imported"] == 0  # already there
    report["tracks"][0]["detected_frames"] = 7
    (rep_dir / "report.json").write_text(json.dumps(report))
    with pytest.raises(RuntimeError, match="ne ujemajo"):
        s.import_labels()

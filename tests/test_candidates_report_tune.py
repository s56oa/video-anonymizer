import json
from types import SimpleNamespace

import numpy as np

from video_anonymizer.report import Report
from video_anonymizer.tune import tune


def fb(i, conf, missed=0):
    return SimpleNamespace(id=i, missed=missed, conf=conf)


def test_report_keeps_candidates_apart_with_prefixed_keys_and_cards(tmp_path):
    r = Report(tmp_path / "rep", "clip", 30.0, review_dir=tmp_path / "priv", max_candidates=2)
    frame = np.full((200, 300, 3), 90, np.uint8)
    r.observe(0, 0, "plate", fb(0, 0.9), frame, (10, 10, 110, 60))
    for i, c in enumerate((0.26, 0.3, 0.4, 0.5)):  # 4 candidate tracks, capped to 2 cards
        r.observe(0, 0, "face", fb(i, c), frame, (120, 10 + 20 * i, 150, 40 + 20 * i), candidate=True)
    summary = r.finish(1)
    rep = json.loads((tmp_path / "rep" / "clip_report" / "report.json").read_text())
    assert [t["key"] for t in rep["tracks"]] == ["plate:0:0"]
    assert sorted(c["key"] for c in rep["candidates"]) == [f"cand:face:0:{i}" for i in range(4)]
    assert summary["face"] == 0 and summary["candidates_face"] == 4  # candidates are not tracks
    html = (tmp_path / "priv" / "clip_review_PRIVATE" / "review_UNBLURRED.html").read_text()
    cards = json.loads(html.split("const CARDS=")[1].split(", PREV=")[0])
    assert sum(1 for c in cards if c["cand"]) == 2 and sum(1 for c in cards if not c["cand"]) == 1
    assert {c["conf"] for c in cards if c["cand"]} == {0.26, 0.5}  # even sample spans the confidence range


def test_candidates_are_not_collected_without_review_dir(tmp_path):
    r = Report(tmp_path / "rep", "clip", 30.0)
    r.observe(0, 0, "face", fb(0, 0.3), np.zeros((50, 50, 3), np.uint8), (0, 0, 20, 20), candidate=True)
    r.finish(1)
    assert all(s.crop is None for s in r.tracks.values())  # original pixels are never kept without a review dir


def row(key, kind, conf, det=3):
    return dict(key=key, kind=kind, stream=0, id=0, detected_frames=det, coasted_frames=0, max_conf=conf, dropped=False)


def write(tmp_path, report, labels):
    (tmp_path / "r.json").write_text(json.dumps(report))
    (tmp_path / "l.json").write_text(json.dumps({"video": "x", "labels": labels}))
    return tune(tmp_path / "r.json", tmp_path / "l.json")


def test_tune_sizes_a_lower_threshold_from_candidate_labels(tmp_path):
    cands = [row(f"cand:plate:0:{i}", "plate", c) for i, c in enumerate((0.55, 0.5, 0.45, 0.4, 0.35, 0.3))]
    labels = {c["key"]: ("true" if c["max_conf"] >= 0.4 else "false") for c in cands}  # real above 0.4, junk below
    rep = {"tracks": [row("plate:0:0", "plate", 0.9)], "candidates": cands}
    labels["plate:0:0"] = "true"
    out = write(tmp_path, rep, labels)
    assert "4 real, 2 false" in out
    assert "--plate-conf 0.35 would add 4 real vs 1 false" in out  # 4/5 = 80 % >= 70 %; 0.30 would be 4/6 = 67 %
    strict = tune(tmp_path / "r.json", tmp_path / "l.json", min_precision=0.9)
    assert "--plate-conf 0.40 would add 4 real vs 0 false" in strict


def test_tune_candidate_suggestion_adds_the_face_offset_and_can_say_keep(tmp_path):
    cands = [row(f"cand:face:0:{i}", "face", c) for i, c in enumerate((0.5, 0.4, 0.3))]
    out = write(tmp_path, {"tracks": [row("face:0:0", "face", 0.9)], "candidates": cands},
                {**{c["key"]: "true" for c in cands}, "face:0:0": "true"})
    assert "--face-conf 0.33" in out  # 0.30 + 0.03 offset of the native face model
    junk = [row(f"cand:face:0:{i}", "face", c) for i, c in enumerate((0.5, 0.4, 0.3))]
    out = write(tmp_path, {"tracks": [row("face:0:0", "face", 0.9)], "candidates": junk},
                {**{c["key"]: "false" for c in junk}, "face:0:0": "true"})
    assert "keep the current threshold; no cutoff adds tracks" in out


def test_tune_works_with_candidates_only_and_without_candidates(tmp_path):
    cands = [row("cand:plate:0:0", "plate", 0.4)]
    assert "1 real, 0 false" in write(tmp_path, {"tracks": [], "candidates": cands}, {"cand:plate:0:0": "true"})
    out = write(tmp_path, {"tracks": [row("plate:0:0", "plate", 0.9)]}, {"plate:0:0": "true"})  # old report.json
    assert "candidates below" not in out


def test_candidate_cap_applies_per_kind(tmp_path):
    r = Report(tmp_path / "rep", "clip", 30.0, review_dir=tmp_path / "priv", max_candidates=3)
    frame = np.full((200, 300, 3), 90, np.uint8)
    for kind in ("face", "plate"):
        for i in range(6):
            r.observe(0, 0, kind, fb(i, 0.25 + 0.05 * i), frame, (10, 10 + 20 * i, 40, 40 + 20 * i), candidate=True)
    r.finish(1)
    html = (tmp_path / "priv" / "clip_review_PRIVATE" / "review_UNBLURRED.html").read_text()
    cards = json.loads(html.split("const CARDS=")[1].split(", PREV=")[0])
    assert sorted(c["kind"] for c in cards) == ["face"] * 3 + ["plate"] * 3

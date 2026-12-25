import numpy as np

from video_anonymizer import detections as dc

META = dict(version=dc.FORMAT_VERSION, src_size=10, src_mtime_ns=5, width=64, height=48, fps=30.0, grid=[1, 1],
            detect_every=1, backend="native", plate_backend="coreml", start=0.0, limit=None,
            face_model="m.mlpackage", plate_model="p", face_floor=0.22, plate_floor=0.25)


def test_roundtrip_and_per_frame_threshold(tmp_path):
    rows = np.array([[0, 1, 2, 3, 4, 0.3], [0, 5, 6, 7, 8, 0.9], [2, 1, 1, 9, 9, 0.5]], np.float32)
    d = dc.Detections(dict(META), 4, {(0, "plate"): rows})
    path = tmp_path / "x.detections.npz"
    dc.save(path, d)
    back = dc.load(path)
    assert back.n_frames == 4 and back.meta == d.meta
    pf = back.per_frame(0, "plate", 0.0)
    assert [len(x) for x in pf] == [2, 0, 1, 0]
    assert [len(x) for x in back.per_frame(0, "plate", 0.4)] == [1, 0, 1, 0]  # raising the threshold needs no re-detect
    assert back.per_frame(1, "face", 0.0) == [[], [], [], []]  # nothing stored for this stream/kind
    assert not list(tmp_path.glob("*.part*"))


def test_frames_skipped_by_detect_every_are_none(tmp_path):
    d = dc.Detections(dict(META, detect_every=3), 7, {})
    assert [x is None for x in d.per_frame(0, "face", 0.0)] == [False, True, True, False, True, True, False]


def test_corrupt_or_missing_cache_loads_as_none(tmp_path):
    bad = tmp_path / "bad.npz"
    bad.write_bytes(b"garbage")
    assert dc.load(bad) is None and dc.load(tmp_path / "missing.npz") is None


def test_reusable_rules():
    assert dc.reusable(META, dict(META)) is None
    assert dc.reusable(META, dict(META, face_floor=0.4, plate_floor=0.6)) is None  # raised thresholds are fine
    assert "face_floor" in dc.reusable(META, dict(META, face_floor=0.1))  # lowered: cached data is incomplete
    assert "src_mtime_ns" in dc.reusable(META, dict(META, src_mtime_ns=6))
    assert "grid" in dc.reusable(META, dict(META, grid=[2, 2]))
    assert "detect_every" in dc.reusable(META, dict(META, detect_every=3))

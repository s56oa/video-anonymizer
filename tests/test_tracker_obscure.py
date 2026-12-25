import numpy as np

from video_anonymizer.obscure import obscure, pad_box
from video_anonymizer.tracker import BoxTracker


def box(x, y=0, s=10):
    return np.array([x, y, x + s, y + s], dtype=float)


def test_track_survives_missed_detections_then_expires():
    t = BoxTracker(max_missed=3)
    assert len(t.update([box(0)])) == 1
    for _ in range(3):
        assert len(t.coast()) == 1
    assert t.coast() == []


def test_moving_box_keeps_single_track_and_extrapolates():
    t = BoxTracker(max_missed=5)
    for x in (0, 3, 6, 9):
        out = t.update([box(x)])
    assert len(out) == 1
    assert t.coast()[0][0] > 9


def test_distinct_boxes_get_distinct_tracks():
    t = BoxTracker()
    assert len(t.update([box(0), box(100)])) == 2


def test_pad_box_clips_to_frame():
    assert pad_box((2, 2, 10, 10), 0.5, 4, 12, 12) == (0, 0, 12, 12)


def test_pixelate_destroys_detail_and_mask_blacks_out():
    rng = np.random.default_rng(0)
    img = rng.integers(0, 255, (40, 40, 3), dtype=np.uint8)
    orig = img.copy()
    obscure(img, (10, 10, 30, 30), "pixelate", cells=2)
    assert np.array_equal(img[:10], orig[:10]) and not np.array_equal(img[10:30, 10:30], orig[10:30, 10:30])
    assert len(np.unique(img[10:30, 10:30].reshape(-1, 3), axis=0)) <= 4
    obscure(img, (10, 10, 30, 30), "mask")
    assert img[10:30, 10:30].max() == 0


def test_tracker_records_confidence_and_stable_ids():
    t = BoxTracker()
    d = np.append(box(0), 0.7)
    t.update([d])
    first_id = t.tracks[0].id
    t.update([np.append(box(1), 0.9)])
    assert t.tracks[0].id == first_id and t.tracks[0].conf == 0.9
    t.coast()
    assert t.tracks[0].missed == 1

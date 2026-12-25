import numpy as np

from video_anonymizer.windows import merge_detections, split_windows


def covered(w, h, wins):
    m = np.zeros((h, w), bool)
    for x1, y1, x2, y2 in wins:
        m[y1:y2, x1:x2] = True
    return m.all()


def test_stream_that_fits_is_a_single_window():
    assert split_windows(1280, 960, 1280, 960) == [(0, 0, 1280, 960)]
    assert split_windows(640, 480, 1280, 960) == [(0, 0, 640, 480)]


def test_large_stream_gets_four_overlapping_windows_covering_everything():
    wins = split_windows(2560, 1920, 1280, 960, overlap=128)
    assert len(wins) == 4  # overlap must not add a row/column of windows
    assert covered(2560, 1920, wins)
    xs = sorted({(x1, x2) for x1, _, x2, _ in wins})
    assert xs[0][1] - xs[1][0] >= 128  # neighbours share at least `overlap` px
    assert all(0 <= x1 < x2 <= 2560 and 0 <= y1 < y2 <= 1920 for x1, y1, x2, y2 in wins)
    assert all(x2 - x1 <= 1280 * 1.1 and y2 - y1 <= 960 * 1.1 for x1, y1, x2, y2 in wins)


def test_odd_sizes_are_covered():
    for w, h in [(1919, 1081), (3000, 1000), (1281, 961)]:
        assert covered(w, h, split_windows(w, h, 1280, 960))


def test_object_on_window_edge_is_whole_in_one_window():
    wins = split_windows(2560, 1920, 1280, 960)
    # a 100x50 px plate straddling the x=1280 boundary
    x1, x2, y1, y2 = 1230, 1330, 400, 450
    assert any(wx1 <= x1 and x2 <= wx2 and wy1 <= y1 and y2 <= wy2 for wx1, wy1, wx2, wy2 in wins)


def box(x1, y1, x2, y2, c):
    return np.array([x1, y1, x2, y2, c], dtype=float)


def test_merge_removes_duplicate_and_keeps_most_confident():
    out = merge_detections([box(0, 0, 100, 50, 0.4), box(2, 1, 101, 51, 0.8)])
    assert len(out) == 1 and out[0][4] == 0.8


def test_merge_removes_partial_box_contained_in_full_one():
    out = merge_detections([box(0, 0, 100, 50, 0.9), box(60, 5, 100, 45, 0.3)])
    assert len(out) == 1 and out[0][4] == 0.9


def test_merge_keeps_distinct_boxes():
    assert len(merge_detections([box(0, 0, 50, 50, 0.9), box(200, 0, 250, 50, 0.5)])) == 2
    assert merge_detections([]) == []

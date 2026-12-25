import numpy as np

from video_anonymizer.offline import TrackRec, attach_weak, build_plan, expand, link, select


def det(x, y=0, s=20, c=0.9):
    return np.array([x, y, x + s, y + s, c], dtype=float)


def rec(frames, boxes, confs=None):
    return TrackRec("plate", 0, 0, list(frames), [np.array(b, dtype=float) for b in boxes],
                    list(confs or [0.9] * len(frames)))


def test_link_follows_a_moving_box_and_bridges_a_gap():
    per = [[det(2 * f)] if f not in (4, 5, 6) else [] for f in range(12)]
    tracks = link(per, "plate", 0, max_gap=5)
    assert len(tracks) == 1 and tracks[0].frames == [0, 1, 2, 3, 7, 8, 9, 10, 11]


def test_link_splits_when_gap_exceeds_max_gap():
    per = [[det(0)]] + [[] for _ in range(6)] + [[det(0)]]
    assert len(link(per, "plate", 0, max_gap=3)) == 2


def test_link_skips_frames_where_no_detector_ran():
    per = [[det(0)], None, None, [det(2)], None, None, [det(4)]]  # detect_every=3
    tracks = link(per, "plate", 0, max_gap=1)  # None frames must not count as misses
    assert len(tracks) == 1 and tracks[0].frames == [0, 3, 6]


def test_two_separate_objects_make_two_tracks():
    per = [[det(0), det(200)] for _ in range(4)]
    assert len(link(per, "plate", 0, max_gap=3)) == 2


def test_select_min_hits_and_solo_conf():
    weak = rec([5], [[0, 0, 10, 10]], [0.3])
    strong_single = rec([5], [[0, 0, 10, 10]], [0.8])
    pair = rec([5, 6], [[0, 0, 10, 10]] * 2, [0.3, 0.3])
    select([weak, strong_single, pair], min_hits=2, solo_conf=0.5)
    assert (weak.dropped, strong_single.dropped, pair.dropped) == (True, False, False)
    select([weak], min_hits=1, solo_conf=0.5)
    assert not weak.dropped


def test_expand_interpolates_between_detections():
    out = expand(rec([10, 20], [[0, 0, 10, 10], [100, 0, 110, 10]]), n_frames=100, tail=0, lead=0)
    assert sorted(out) == list(range(10, 21))
    assert out[10][2] == 0 and out[20][2] == 0 and out[15][2] == 1
    assert np.allclose(out[15][0], [50, 0, 60, 10])


def test_expand_tail_and_lead_are_independent():
    out = expand(rec([50, 51], [[100, 0, 120, 20], [102, 0, 122, 20]]), n_frames=200, tail=15, lead=5)
    assert min(out) == 45 and max(out) == 66  # 5 guard frames before, 15 after
    assert out[45][2] == 1 and out[50][2] == 0
    assert out[49][0][0] < 100 < out[66][0][0]  # extrapolates backwards and forwards along the motion
    assert out[60][0][0] == out[66][0][0]  # velocity extrapolation stops after a few frames, the box is held


def test_expand_is_clipped_to_the_video():
    out = expand(rec([2, 3], [[0, 0, 10, 10]] * 2), n_frames=6, tail=15, lead=15)
    assert min(out) == 0 and max(out) == 5


def test_single_detection_extends_with_a_constant_box():
    out = expand(rec([20], [[5, 5, 15, 15]]), n_frames=100, tail=3, lead=3)
    assert all(np.allclose(out[f][0], [5, 5, 15, 15]) for f in (17, 20, 23))


def box(x, y=0, s=20, c=0.1):
    return np.array([x, y, x + s, y + s, c], dtype=float)


def test_attach_weak_chains_backwards_and_stops_after_a_gap_of_misses():
    t = rec([20], [[100, 0, 120, 20]])
    weak = [None] * 30
    weak = [[] for _ in range(30)]
    for f in (19, 18, 16, 15):  # frame 17 missing: a one-frame hole is bridged
        weak[f] = [box(100 - (20 - f))]
    for f in (10, 9):  # beyond 3 consecutive misses (14, 13, 12 -> stop): never reached
        weak[f] = [box(90)]
    attach_weak(t, weak, reach=15)
    assert [f for f, _, _ in t.pre] == [15, 16, 18, 19]  # earliest first
    assert all(c == 0.1 for _, _, c in t.pre)


def test_attach_weak_ignores_detections_elsewhere_and_unrun_frames():
    t = rec([20], [[100, 0, 120, 20]])
    weak = [[] for _ in range(30)]
    weak[19] = [box(500)]  # far away: not the same target
    weak[18] = None  # detector did not run: neither evidence nor a miss
    weak[17] = [box(99)]
    attach_weak(t, weak, reach=15)
    assert [f for f, _, _ in t.pre] == [17]


def test_attach_weak_respects_reach():
    t = rec([20], [[100, 0, 120, 20]])
    weak = [[box(100)] for _ in range(30)]
    attach_weak(t, weak, reach=4)
    assert [f for f, _, _ in t.pre] == [16, 17, 18, 19]


def test_expand_uses_weak_chain_then_guard_lead():
    t = rec([20, 21], [[100, 0, 120, 20]] * 2)
    t.pre = [(17, np.array([100.0, 0, 120, 20]), 0.15), (19, np.array([100.0, 0, 120, 20]), 0.12)]
    out = expand(t, n_frames=100, tail=0, lead=2)
    assert min(out) == 15  # earliest evidence is frame 17, plus 2 guard frames
    assert out[17][2] == 1 and out[18][2] == 1 and out[19][2] == 1  # evidence frames + the interpolated hole
    assert out[20][2] == 0 and out[16][2] == 1


def test_plan_covers_frames_before_a_late_first_detection():
    """The streaming tracker left every frame before a late first detection unobscured."""
    per = {(0, "plate"): [[det(100, 0)] if 50 <= f < 70 else [] for f in range(100)]}
    plan = build_plan(per, 100, max_missed=15, min_hits=2, solo_conf=0.5, lead=5, tail=5)
    covered = [f for f in range(100) if plan.frames[f]]
    assert covered == list(range(45, 75))  # 5 guard frames before, 5 after
    assert all(fb.missed == 0 for f in range(50, 70) for fb in plan.frames[f])


def test_plan_extends_further_back_only_where_weak_detections_exist():
    strong = {(0, "plate"): [[det(100, 0)] if 50 <= f < 70 else [] for f in range(100)]}
    weak = {(0, "plate"): [[box(100, 0)] if 44 <= f < 50 else [] for f in range(100)]}  # 6 weak frames just before
    plan = build_plan(strong, 100, max_missed=15, min_hits=2, solo_conf=0.5, lead=3, weak_by_key=weak, tail=0)
    covered = [f for f in range(100) if plan.frames[f]]
    assert covered[0] == 41 and covered[-1] == 69  # earliest weak evidence 44 minus 3 guard frames; tail 0
    assert plan.tracks[0].pre and [fb.missed for fb in plan.frames[44]] == [1]


def test_plan_reports_dropped_tracks_without_obscuring_them():
    per = {(0, "face"): [[det(0, c=0.3)] if f == 5 else [] for f in range(20)]}
    plan = build_plan(per, 20, max_missed=15, min_hits=2, solo_conf=0.5)
    assert all(not fb for fb in plan.frames)
    assert [len(x) for x in plan.dropped].count(1) == 1 and plan.tracks[0].dropped


def test_attach_weak_also_chains_forwards_and_stops_after_misses():
    t = rec([20], [[100, 0, 120, 20]])
    weak = [[] for _ in range(40)]
    for f in (21, 22, 24):  # hole at 23 is bridged
        weak[f] = [box(100 + (f - 20))]
    weak[30] = [box(100)]  # beyond 3 consecutive misses: not reached
    attach_weak(t, weak, reach=15)
    assert [f for f, _, _ in t.post] == [21, 22, 24] and t.pre == []


def test_attach_weak_forward_stops_at_the_end_of_the_video():
    t = rec([8], [[100, 0, 120, 20]])
    attach_weak(t, [[box(100)] for _ in range(10)], reach=15)
    assert [f for f, _, _ in t.post] == [9]


def test_expand_uses_forward_weak_chain_then_guard_tail():
    t = rec([20, 21], [[100, 0, 120, 20]] * 2)
    t.post = [(23, np.array([100.0, 0, 120, 20]), 0.15), (25, np.array([100.0, 0, 120, 20]), 0.12)]
    out = expand(t, n_frames=100, tail=2, lead=0)
    assert max(out) == 27  # latest evidence is frame 25, plus 2 guard frames
    assert out[22][2] == 1 and out[24][2] == 1  # interpolated holes between strong end and weak chain
    assert out[21][2] == 0 and out[23][2] == 1 and out[27][2] == 1


def test_plan_extends_forward_only_where_weak_detections_exist():
    strong = {(0, "plate"): [[det(100, 0)] if 50 <= f < 70 else [] for f in range(100)]}
    weak = {(0, "plate"): [[box(100, 0)] if 70 <= f < 75 else [] for f in range(100)]}
    plan = build_plan(strong, 100, max_missed=15, min_hits=2, solo_conf=0.5, lead=0, weak_by_key=weak, tail=2)
    covered = [f for f in range(100) if plan.frames[f]]
    assert covered[0] == 50 and covered[-1] == 76  # last weak evidence 74 plus 2 guard frames


def test_uncovered_candidates_keeps_only_tracks_the_plan_does_not_hide():
    from video_anonymizer.offline import FrameBox, uncovered_candidates

    pad = lambda b: tuple(b)  # noqa: E731 - no extra padding in this test
    plan_frames = [[FrameBox("plate", 0, 0, np.array([0.0, 0, 100, 100]), 0.9, 0)] for _ in range(10)]
    inside = rec(range(10), [[20, 20, 40, 40]] * 10)  # fully inside the obscured box on every frame
    outside = rec(range(10), [[300, 300, 340, 340]] * 10)  # elsewhere
    mostly_inside = rec(range(10), [[20, 20, 40, 40]] * 7 + [[300, 300, 340, 340]] * 3)  # 30 % uncovered: hidden
    mostly_outside = rec(range(10), [[20, 20, 40, 40]] * 3 + [[300, 300, 340, 340]] * 7)
    other_stream = rec(range(10), [[20, 20, 40, 40]] * 10)
    other_stream.stream = 1  # same pixels but another camera: not covered by stream 0's box
    got = uncovered_candidates([inside, outside, mostly_inside, mostly_outside, other_stream], plan_frames, pad)
    assert got == [outside, mostly_outside, other_stream]


def test_uncovered_candidates_needs_most_of_the_area_covered():
    from video_anonymizer.offline import FrameBox, uncovered_candidates

    plan_frames = [[FrameBox("face", 0, 0, np.array([0.0, 0, 100, 100]), 0.9, 0)]]
    half_in = rec([0], [[80, 0, 120, 40]])  # 20 of 40 px wide inside = 50 %: counts as covered at the default
    barely_in = rec([0], [[95, 0, 135, 40]])  # 12.5 % inside
    assert uncovered_candidates([half_in, barely_in], plan_frames, lambda b: tuple(b)) == [barely_in]

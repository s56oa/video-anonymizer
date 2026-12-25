from types import SimpleNamespace

import numpy as np

from video_anonymizer.report import Report


def feed(r):
    frame = np.full((200, 300, 3), 90, np.uint8)
    t = SimpleNamespace(id=0, missed=0, conf=0.8)
    r.observe(0, 0, "plate", t, frame, (10, 10, 110, 60))
    r.preview(0, frame, [("plate", 0, t, (10, 10, 110, 60))])
    return r.finish(1)


def test_without_review_dir_no_original_pixels_are_kept_or_written(tmp_path):
    r = Report(tmp_path / "rep", "clip", 30.0)
    feed(r)
    assert all(s.crop is None for s in r.tracks.values())
    names = {p.name for p in (tmp_path / "rep" / "clip_report").iterdir()}
    assert "report.json" in names and not any("UNBLURRED" in n or n.endswith(".html") for n in names)


def test_review_html_goes_to_a_separate_private_dir(tmp_path):
    r = Report(tmp_path / "rep", "clip", 30.0, review_dir=tmp_path / "private")
    feed(r)
    private = tmp_path / "private" / "clip_review_PRIVATE"
    assert (private / "review_UNBLURRED.html").exists() and (private / "README_PRIVATE.txt").exists()
    assert not list((tmp_path / "rep").rglob("*.html"))  # nothing unblurred in the shareable report dir
    html = (private / "review_UNBLURRED.html").read_text()
    assert "../../rep/clip_report/frame_000000" in html  # preview links resolve across the two dirs

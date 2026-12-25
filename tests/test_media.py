from video_anonymizer.media import find_videos


def test_find_videos_filters_by_extension(tmp_path):
    (tmp_path / "a.mp4").touch()
    (tmp_path / "b.txt").touch()
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "c.MOV").touch()
    assert [p.name for p in find_videos(tmp_path)] == ["a.mp4", "c.MOV"]

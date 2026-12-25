"""Inputs and failures that once produced a wrong or unobscured result while reporting success."""
import json
import shutil
import subprocess

import cv2
import numpy as np
import pytest

from test_pipeline_e2e import FakeFace, FixedPlate, clip, have_hevc_vt  # noqa: F401 - clip is a fixture
from video_anonymizer import cli
from video_anonymizer.detectors import PlateDetector, _CheckedSession
from video_anonymizer.gui.session import Session
from video_anonymizer.media import find_videos, grab_frame, missing_seconds, output_paths, probe
from video_anonymizer.pipeline import FrameReader, Options, _decode_cmd, anonymize

needs_ffmpeg = pytest.mark.skipif(not have_hevc_vt(), reason="needs ffmpeg with a working hevc_videotoolbox (macOS)")
FAKES = {"face": FakeFace(), "plate": FixedPlate()}


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def decode(path, o=None):
    info, o = probe(path), o or Options()
    r = FrameReader(_decode_cmd(path, o, info), info.width, info.height)
    frames = list(r)
    r.close()
    return info, frames


def times(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "frame=pts_time", "-of",
                          "csv=p=0", str(path)], capture_output=True, text=True).stdout
    return [float(x.strip(",")) for x in out.split()]


# ---- 1. a failing plate model must stop the run ----------------------------------------------------------------

def broken_plate_detector(message):
    class Library:  # behaves like open_image_models: every inference error becomes "nothing found"
        def predict(self, img):
            try:
                self.model.run(None, {})
            except Exception:  # noqa: BLE001
                return []

    class Session_:
        def run(self, *a):
            raise RuntimeError(message)

    d = object.__new__(PlateDetector)
    d.det = Library()
    d.det.model = _CheckedSession(Session_())
    return d


def test_tile_without_plates_is_not_an_error():
    assert broken_plate_detector("runtime shape ({0}) has zero elements. Not supported")(None) == []


@needs_ffmpeg
def test_failing_plate_model_fails_the_video_and_caches_nothing(clip, tmp_path):  # noqa: F811
    dst = tmp_path / "x_anon.mp4"
    with pytest.raises(RuntimeError, match="plate detector failed: out of memory"):
        anonymize(clip, dst, probe(clip), Options(), {"face": FakeFace(), "plate": broken_plate_detector("out of memory")})
    assert list(tmp_path.glob("x_anon*")) == []


# ---- 2. same names, own products -------------------------------------------------------------------------------

def test_outputs_are_distinct_and_keep_subfolders(tmp_path):
    for n in ("a/front.mp4", "b/front.mp4", "b/front.MOV", "top.mp4"):
        (tmp_path / n).parent.mkdir(exist_ok=True)
        (tmp_path / n).touch()
    out = output_paths(tmp_path, find_videos(tmp_path), tmp_path / "o")
    names = sorted(str(p.relative_to(tmp_path / "o")) for p in out.values())
    assert names == ["a/front_anon.mp4", "b/front_mov_anon.mp4", "b/front_mp4_anon.mp4", "top_anon.mp4"]


def test_own_products_are_not_picked_up_again(tmp_path):
    (tmp_path / "out").mkdir()
    for n in ("v.mp4", "v_anon.mp4", "v_anon.detections.npz", "out/w_anon.mp4"):
        (tmp_path / n).touch()
    assert [p.name for p in find_videos(tmp_path, tmp_path / "out")] == ["v.mp4"]
    assert [p.name for p in find_videos(tmp_path, tmp_path)] == ["w_anon.mp4", "v.mp4"]  # output == input folder


@needs_ffmpeg
def test_batch_processes_same_named_videos_and_reports_foreign_output(clip, tmp_path, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr("video_anonymizer.pipeline.build_detectors", lambda o: FAKES)
    src, out = tmp_path / "src", tmp_path / "out"
    for n in ("a", "b"):
        (src / n).mkdir(parents=True)
        shutil.copy(clip, src / n / "front.mp4")
    assert cli.main(["run", str(src), "-o", str(out), "--report", str(tmp_path / "rep")]) == 0
    assert (out / "a/front_anon.mp4").exists() and (out / "b/front_anon.mp4").exists()
    assert len(list((tmp_path / "rep").rglob("report.json"))) == 2
    assert cli.main(["run", str(src), "-o", str(out)]) == 0  # really done: skipped
    before = (out / "a/front_anon.mp4").read_bytes()
    other = tmp_path / "other" / "front.mp4"
    other.parent.mkdir()
    ff("-i", clip, "-t", "1", "-c", "copy", other)
    assert cli.main(["run", str(other), "-o", str(out / "a")]) == 1
    assert "made from another video" in capsys.readouterr().err and (out / "a/front_anon.mp4").read_bytes() == before


@needs_ffmpeg
def test_window_refuses_to_mix_two_videos_with_one_name(clip, tmp_path):  # noqa: F811
    s = Session(tmp_path / "out", tmp_path, FAKES)
    s.open(str(clip))
    s.start_detect({}, [1, 1])
    s._thread.join(30)
    s.summary(s.state()["video"]["settings"])
    other = tmp_path / "other" / clip.name
    other.parent.mkdir()
    ff("-i", clip, "-t", "1", "-c", "copy", other)
    with pytest.raises(RuntimeError, match="drugega videa"):
        s.open(str(other))
    assert json.loads((tmp_path / "out/in_anon.project.json").read_text())["source"]["src_size"] == clip.stat().st_size


# ---- 3. rotated video ------------------------------------------------------------------------------------------

@needs_ffmpeg
@pytest.mark.parametrize("angle,size", [(90, (240, 320)), (270, (240, 320)), (180, (320, 240))])
def test_rotated_video_comes_out_upright_and_obscured_in_place(clip, tmp_path, angle, size):  # noqa: F811
    rot, dst = tmp_path / "rot.mp4", tmp_path / "rot_anon.mp4"
    ff("-display_rotation", angle, "-i", clip, "-c", "copy", rot)
    info = probe(rot)
    assert (info.width, info.height) == size
    anonymize(rot, dst, info, Options(mode="mask"), FAKES)
    shown = []
    for p in (rot, dst):  # both as a player shows them
        ff("-i", p, "-frames:v", "1", tmp_path / "f.png")
        shown.append(cv2.imread(str(tmp_path / "f.png")).astype(int))
    assert shown[0].shape == shown[1].shape == (size[1], size[0], 3)
    assert shown[1][75:95, 60:120].max() < 40  # FixedPlate's box
    assert np.abs(shown[0][225:] - shown[1][225:]).mean() < 12  # the rest is the same picture, not scrambled


# ---- 4. variable frame rate ------------------------------------------------------------------------------------

@pytest.fixture
def vfr(clip, tmp_path):  # noqa: F811
    p = tmp_path / "vfr.mp4"  # 1 s at 10 fps, then 5 fps
    ff("-i", clip, "-vf", "select='lt(n,10)+not(mod(n,2))'", "-fps_mode", "vfr", "-c:v", "libx264", "-c:a", "copy", p)
    return p


@needs_ffmpeg
def test_constant_rate_is_left_alone(clip):  # noqa: F811
    assert probe(clip).times is None and "-vf" not in _decode_cmd(clip, Options(), probe(clip))


@needs_ffmpeg
def test_variable_rate_keeps_its_timing(vfr, tmp_path):
    info = probe(vfr)
    assert info.vfr and info.fps == 10
    dst = tmp_path / "vfr_anon.mp4"
    anonymize(vfr, dst, info, Options(), FAKES)
    _, src = decode(vfr)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(dst), "-f", "rawvideo", "-pix_fmt", "bgr24",
                    str(tmp_path / "raw")], check=True)
    out = np.fromfile(tmp_path / "raw", np.uint8).reshape(-1, 240, 320, 3).astype(int)
    t = times(vfr)
    for i in range(0, len(t), 3):  # what is on screen at each source frame's time is that very frame
        k = int(round(t[i] * 10))
        single = tmp_path / "s.png"
        ff("-ss", max(0, t[i] - 0.01), "-i", vfr, "-frames:v", "1", single)
        want = cv2.imread(str(single)).astype(int)[130:]
        assert np.abs(out[k][130:] - want).mean() < 12
    assert abs(times(dst)[-1] - t[-1]) <= 0.2


@needs_ffmpeg
@pytest.mark.parametrize("start", [0.0, 0.7, 1.45])
@pytest.mark.parametrize("rate", ["clip", "vfr"])
def test_window_shows_the_frame_that_was_detected(request, rate, start):
    path = request.getfixturevalue(rate)
    info, frames = decode(path, Options(start_seconds=start))
    for n in sorted({0, 1, 2, 3, 6, 9, len(frames) - 2, len(frames) - 1} & set(range(len(frames)))):
        got = grab_frame(info, n, start)[::3, ::3].astype(np.int16)
        diffs = [np.abs(got - f[::3, ::3]).mean() for f in frames]
        assert diffs[n] == min(diffs), n


# ---- 5. cut-off input ------------------------------------------------------------------------------------------

@needs_ffmpeg
def test_cut_off_video_is_reported(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("video_anonymizer.pipeline.build_detectors", lambda o: FAKES)
    whole, cut = tmp_path / "whole.mkv", tmp_path / "cut.mkv"
    ff("-f", "lavfi", "-i", "testsrc2=d=6:s=320x240:r=10", "-c:v", "libx264", "-g", "10", "-pix_fmt", "yuv420p", whole)
    cut.write_bytes(whole.read_bytes()[:whole.stat().st_size // 2])
    assert cli.main(["run", str(whole), "-o", str(tmp_path / "o")]) == 0
    assert cli.main(["run", str(cut), "-o", str(tmp_path / "o")]) == 1
    assert "INCOMPLETE" in capsys.readouterr().err and (tmp_path / "o/cut_anon.mp4").exists()


@needs_ffmpeg
def test_trials_and_longer_audio_are_not_called_incomplete(clip, tmp_path):  # noqa: F811
    long_audio = tmp_path / "long.mp4"
    ff("-i", clip, "-f", "lavfi", "-i", "sine=d=9", "-map", "0:v", "-map", "1:a", "-c:v", "copy", long_audio)
    assert missing_seconds(probe(long_audio), 30) == 0
    assert missing_seconds(probe(clip), 10, start=1, limit=1) == 0
    assert missing_seconds(probe(clip), 10) == pytest.approx(2)

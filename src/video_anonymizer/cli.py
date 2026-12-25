import argparse
import dataclasses
import sys
from pathlib import Path

from . import __version__
from .media import find_videos, output_paths, probe


def _cmd_info(args: argparse.Namespace) -> int:
    videos = find_videos(args.input)
    if not videos:
        print(f"No videos found in {args.input}", file=sys.stderr)
        return 1
    for v in videos:
        i = probe(v)
        print(f"{i.path}: {i.width}x{i.height} {i.fps:.2f}fps{' (variable, converted)' if i.vfr else ''} {i.duration:.1f}s audio={i.has_audio}")
    return 0


def _grid(text: str) -> tuple[int, int]:
    try:
        c, r = text.lower().split("x")
        return int(c), int(r)
    except ValueError:
        raise argparse.ArgumentTypeError("expected COLSxROWS, e.g. 2x2") from None


def _cmd_run(args: argparse.Namespace) -> int:
    from . import detections as dcache
    from .pipeline import Options, anonymize, build_detectors, cache_path

    videos = find_videos(args.input, args.output)
    if not videos:
        print(f"No videos found in {args.input}", file=sys.stderr)
        return 1
    opts = Options(
        models_dir=args.models_dir, grid=args.grid, mode=args.mode, cells=args.cells, pad=args.pad,
        face_conf=args.face_conf, plate_conf=args.plate_conf, max_missed=args.max_missed,
        min_hits=args.min_hits, solo_conf=args.solo_conf, redetect=args.redetect, lead=args.lead, tail=args.tail, weak_conf=args.weak_conf,
        detect_every=args.detect_every, plate_backend=args.plate_backend, backend=args.backend, bitrate=args.bitrate,
        limit_seconds=args.limit, start_seconds=args.start,
        report_dir=args.report, report_every=args.report_every, report_max_crops=args.report_max_crops,
        review_dir=args.review_dir, candidate_min_conf=args.candidate_min_conf,
        report_max_candidates=args.report_max_candidates,
    )
    args.output.mkdir(parents=True, exist_ok=True)
    models = {}  # built lazily, once, and shared by every video of a batch (not at all if every cache is reusable)

    def detectors():
        if not models:
            models.update(build_detectors(opts))
        return models

    failed, incomplete = [], []
    for v, dst in output_paths(args.input, videos, args.output).items():
        if dst.exists() and not args.overwrite:
            made = dcache.load(cache_path(dst))
            if made and not dcache.same_source(made.meta, v):  # not "already done": this video has no output yet
                print(f"{v}: FAILED: {dst} was made from another video (choose another -o, or --overwrite to replace)",
                      file=sys.stderr)
                failed.append(str(v))
            else:
                print(f"{v}: skipped, {dst} exists{'' if made else ', source not verifiable'} (use --overwrite)")
            continue
        folder = dst.parent.relative_to(args.output)  # reports follow the subfolders, like the videos
        o = dataclasses.replace(opts, report_dir=opts.report_dir and opts.report_dir / folder,
                                review_dir=opts.review_dir and opts.review_dir / folder)
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            res = anonymize(v, dst, probe(v), o, detectors)
        except Exception as e:  # keep going: one bad file must not abort the rest of the folder
            print(f"{v}: FAILED: {e}", file=sys.stderr)
            failed.append(str(v))
            continue
        print(f"{v.name} -> {dst}: {res['frames']} frames in {res['seconds']:.0f}s"
              f"{' (detections reused)' if res['detections_reused'] else ''}, tracks {res['tracks']}, "
              f"dropped {res['dropped_tracks']}, box-frames {res['box_frames']}, "
              f"weak-extended {res['weak_support']['tracks']} tracks (+{res['weak_support']['before']} before, "
              f"+{res['weak_support']['after']} after)")
        if res["missing_seconds"]:
            print(f"{v}: INCOMPLETE: the last {res['missing_seconds']:.1f}s of the video could not be read; "
                  "the source file is probably damaged or cut off", file=sys.stderr)
            incomplete.append(str(v))
        if "report" in res:
            print(f"  report: {res['report']['dir']}  tracks: {res['report']['tracks']}")
    if failed:
        print(f"{len(failed)} failed: {', '.join(failed)}", file=sys.stderr)
    if incomplete:
        print(f"{len(incomplete)} incomplete: {', '.join(incomplete)}", file=sys.stderr)
    return 1 if failed or incomplete else 0


def _cmd_gui(args: argparse.Namespace) -> int:
    try:
        from .gui.app import run
    except ImportError as e:
        print(f"The window needs pywebview (macOS): {e}. Run `uv sync`.", file=sys.stderr)
        return 1
    return run(args.output, args.models_dir, args.input)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="video-anonymizer")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    info = sub.add_parser("info", help="Show properties of video file(s)")
    info.add_argument("input", type=Path)
    info.set_defaults(func=_cmd_info)

    run = sub.add_parser("run", help="Anonymize video file(s)")
    run.add_argument("input", type=Path)
    run.add_argument("-o", "--output", type=Path, default=Path("output"))
    run.add_argument("--mode", choices=["pixelate", "mask"], default="pixelate")
    run.add_argument("--grid", type=_grid, default=(1, 1), help="independent cameras tiled in one frame, e.g. 2x2")
    run.add_argument("--cells", type=int, default=6, help="pixel blocks across a box (lower = stronger)")
    run.add_argument("--pad", type=float, default=0.25, help="box padding as a fraction of box size")
    run.add_argument("--face-conf", type=float, default=0.25)
    run.add_argument("--plate-conf", type=float, default=0.25)
    run.add_argument("--max-missed", type=int, default=15,
                     help="longest detection gap bridged, and how far weak detections may extend a track "
                          "before/after its strong detections")
    run.add_argument("--lead", type=int, default=5,
                     help="guard frames obscured before the earliest evidence of a target (first detection, or first "
                          "weak detection chained to it)")
    run.add_argument("--tail", type=int, default=5,
                     help="guard frames obscured after the latest evidence of a target (last detection, or last "
                          "weak detection chained to it)")
    run.add_argument("--weak-conf", type=float, default=0.10,
                     help="detections between this and --face-conf/--plate-conf only extend a track at its ends; "
                          "set >= those thresholds to disable. Lowering it needs a new detection pass")
    run.add_argument("--min-hits", type=int, default=1,
                     help="drop tracks with fewer detections (unless --solo-conf). 1 = keep everything (default); "
                          "2 removed real plates/faces on the sample, so check the review before using it")
    run.add_argument("--solo-conf", type=float, default=0.5,
                     help="a track with fewer than --min-hits detections is kept if its best one is this confident")
    run.add_argument("--redetect", action="store_true", help="ignore cached detections and detect again")
    run.add_argument("--detect-every", type=int, default=1, help="run detectors every N frames; boxes are interpolated")
    run.add_argument("--backend", choices=["native", "coreml", "cpu"], default="native", help="face detector backend")
    run.add_argument("--plate-backend", choices=["coreml", "cpu"], default="coreml")
    run.add_argument("--bitrate", type=int, help="output bits/s (default: source bitrate)")
    run.add_argument("--models-dir", type=Path, default=Path("models"))
    run.add_argument("--report", type=Path, metavar="DIR", help="write a verification report + preview frames under DIR")
    run.add_argument("--review-dir", type=Path, metavar="DIR",
                     help="also write the UNBLURRED html review under DIR (needs --report); keep it out of shared folders")
    run.add_argument("--candidate-min-conf", type=float, default=0.25,
                     help="with --review-dir: show detections from this confidence up to the threshold that the "
                          "plan does not hide, as candidate cards to label (feeds tune)")
    run.add_argument("--report-max-candidates", type=int, default=200,
                     help="candidate cards per kind (faces, plates) in the review, an even sample by confidence")
    run.add_argument("--overwrite", action="store_true", help="replace existing outputs (default: skip them)")
    run.add_argument("--report-every", type=int, default=60, help="preview frame interval (frames)")
    run.add_argument("--report-max-crops", type=int, default=600, help="tracks shown in the HTML review (even sample by confidence)")
    run.add_argument("--start", type=float, default=0.0, help="start offset in seconds (for trial runs)")
    run.add_argument("--limit", type=float, help="process only N seconds (for trial runs)")
    run.set_defaults(func=_cmd_run)

    gui = sub.add_parser("gui", help="Open the desktop window (preview, labelling, thresholds, render)")
    gui.add_argument("input", type=Path, nargs="?", help="video to open")
    gui.add_argument("-o", "--output", type=Path, default=Path("output"))
    gui.add_argument("--models-dir", type=Path, default=Path("models"))
    gui.set_defaults(func=_cmd_gui)

    tn = sub.add_parser("tune", help="Suggest thresholds from report.json + exported labels.json")
    tn.add_argument("report", type=Path)
    tn.add_argument("labels", type=Path)
    tn.add_argument("--min-precision", type=float, default=0.7,
                    help="share of real targets required among the tracks a lower threshold would add (default 0.7)")
    tn.set_defaults(func=lambda a: print(
        __import__("video_anonymizer.tune", fromlist=["tune"]).tune(a.report, a.labels, a.min_precision)) or 0)

    args = parser.parse_args(argv)
    if getattr(args, "review_dir", None) and not args.report:
        parser.error("--review-dir needs --report")
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

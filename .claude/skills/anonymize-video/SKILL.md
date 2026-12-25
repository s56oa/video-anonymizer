---
name: anonymize-video
description: Run the Video Anonymizer on a video or folder (blurs faces and license plates). Use when the user wants to anonymize, blur or process a dashcam/Tesla video, run the pipeline, do a trial run, or re-render with different settings.
---

# Anonymize a video with this project

Reply to the user in Slovenian. Run commands from the project root with `uv run`.

## Before running
1. `uv sync` if `.venv` is missing or imports fail (`cv2` missing: `uv sync --reinstall-package opencv-python-headless`).
2. The face model `models/yolov8l-face-960x1280.mlpackage` must exist. If not, use the `export-face-model` skill. The plate model downloads itself on first run.
3. Probe the input: `uv run video-anonymizer info <file|dir>`. If the frame is a tiled mosaic of several cameras (e.g. the long sample video is a 2x2 mosaic of four 1280x960 cameras) pass `--grid 2x2`; a single camera uses the default `1x1`.

If the user prefers a window to commands: `uv run video-anonymizer gui <file> -o <out>`.

## Runs
- **Trial first** (20 s): `uv run video-anonymizer run <file> -o <out> --grid 2x2 --start 100 --limit 20 --report <out>`.
- **Full run**: same without `--start/--limit`. Expect about 6x the video length for the detect pass (331 s mosaic: 34 min) plus ~2 min render. Tell the user the computer must not sleep and that Ctrl-C leaves no partial output (only `<name>_anon.mp4.part` is cleaned up).
- Output: `<out>/<name>_anon.mp4`; existing outputs are skipped unless `--overwrite`; in a folder one failing video does not stop the rest (exit code 1 at the end).
- `<out>/<name>_anon.detections.npz` caches the slow detect pass. Re-running with changed `--mode/--cells/--pad/--max-missed/--lead/--tail/--min-hits` or *higher* thresholds only re-renders (~2 min, needs `--overwrite`). Changed input, `--grid`, `--detect-every`, backend, start/limit or *lower* thresholds trigger a new detect pass.

## Safety rules
- `--report DIR` writes shareable output (anonymized preview frames, `report.json`).
- `--review-dir DIR` writes `<name>_anon_review_PRIVATE/review_UNBLURRED.html` with crops of the ORIGINAL frames (real faces/plates). Keep it out of shared or committed folders, never share it, never publish it.
- Do not overwrite an existing finished output without the user's go-ahead (`--overwrite` replaces a possibly 600 MB file).
- Detection is not perfect (small or distant plates/faces can be missed); tell the user to review the result before publishing.

## Defaults worth knowing
`--face-conf 0.25 --plate-conf 0.25 --weak-conf 0.10 --lead 5 --tail 5 --max-missed 15 --min-hits 1 --pad 0.25 --cells 6 --mode pixelate`. The user's own run used `--face-conf 0.55 --plate-conf 0.6 --lead 2 --tail 3`. Never raise `--min-hits` to 2 without checking: it dropped real plates and a real face on the sample.

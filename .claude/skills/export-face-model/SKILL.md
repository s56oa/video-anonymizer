---
name: export-face-model
description: Create the CoreML (and optional ONNX) face model models/yolov8l-face-960x1280.mlpackage required by the Video Anonymizer. Use when the face model is missing, `run` fails with "face model not found", or the user wants to rebuild/update the model.
---

# Export the YOLOv8-face model

The model is not in the repo (`models/` is git-ignored). Weights are `yolov8l-face.pt` from github.com/akanametov/yolo-face (release 1.0.0). A `.pt` file is a pickle: only load it from that source, and ask the user before downloading. Licence: the weights derive from Ultralytics YOLOv8 (the repo shows GPL-3.0, Ultralytics itself AGPL-3.0); see `docs/tehnicna-dokumentacija.md#licence-in-odvisnosti`.

## CoreML (default `--backend native`, fp16 on the Neural Engine)
`uv run scripts/export_face_model.py` downloads the weights (ask the user first), checks their SHA-256, exports in an isolated environment with an older stack and moves the result to `models/`. `--weights models/yolov8l-face.pt` uses a local copy, `--force` replaces an existing model. To try another version, use `--models-dir <scratch>` and compare its detections with the current model on a few tiles before replacing it. After editing the dependencies: `uv lock --script scripts/export_face_model.py`.

## ONNX (for `--backend coreml|cpu`)
`uv sync --group bench`, then `YOLO('models/yolov8l-face.pt').export(format='onnx', imgsz=[960,1280], simplify=True, opset=17)` and move the result to `models/yolov8l-face-960x1280.onnx`. After `uv sync --group bench`, run plain `uv sync` again if you want the lean environment (`exclude-dependencies = ["opencv-python"]` in `pyproject.toml` prevents the cv2 breakage seen before).

## Verify
`uv run video-anonymizer run <any video> -o /tmp/x --limit 3 --overwrite` completes, and `uv run pytest -q` is green. The input size (960x1280) must match; the detector reads it from the model, windows are 1280x960.

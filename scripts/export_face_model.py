# /// script
# requires-python = "==3.12.*"
# dependencies = [
#     "coremltools==9.0",
#     "dill==0.4.1",
#     "numpy<2",
#     "torch==2.5.1",
#     "ultralytics==8.4.257",
# ]
# ///
"""Download the face detection weights and export them to the CoreML model that Video Anonymizer uses.

    uv run scripts/export_face_model.py

uv runs this in an environment of its own (the export fails with the current torch and numpy of the project).
The weights come from github.com/akanametov/yolo-face (GPL-3.0) and derive from Ultralytics YOLOv8 (AGPL-3.0): check
these terms before you redistribute the model. Ultralytics is used only here, never by the application.
"""
import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

URL = "https://github.com/akanametov/yolo-face/releases/download/1.0.0/yolov8l-face.pt"
# Of the file this project was developed and measured with; upstream publishes no checksum.
SHA256 = "1e6b1306bece015a8ae29ffa2243e3f93dfba449b7870782286ebf9be4286730"
HEIGHT, WIDTH = 960, 1280  # what the application expects
NAME = f"yolov8l-face-{HEIGHT}x{WIDTH}.mlpackage"


def check(weights: Path) -> None:
    """A .pt file can run code when it is loaded, so only the known one is accepted."""
    with weights.open("rb") as f:
        found = hashlib.file_digest(f, "sha256").hexdigest()
    if found != SHA256:
        sys.exit(f"{weights}: wrong checksum, not loading it\n  expected {SHA256}\n  found    {found}")


def export(weights: Path, work: Path) -> Path:
    # Keep Ultralytics from installing packages, and its settings and usage reports out of the user's account.
    os.environ["YOLO_AUTOINSTALL"] = "false"
    os.environ["YOLO_CONFIG_DIR"] = str(work)
    from ultralytics import YOLO, settings
    settings.update({"sync": False})
    return Path(YOLO(str(weights)).export(format="coreml", imgsz=[HEIGHT, WIDTH], half=True, nms=False))


def verify(model: Path) -> None:
    import coremltools as ct
    from PIL import Image
    net = ct.models.MLModel(str(model))
    image = net.get_spec().description.input[0]
    size = image.type.imageType
    if (size.height, size.width) != (HEIGHT, WIDTH):
        sys.exit(f"exported model has input {size.width}x{size.height}, expected {WIDTH}x{HEIGHT}")
    net.predict({image.name: Image.new("RGB", (WIDTH, HEIGHT))})


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the CoreML face model for Video Anonymizer.")
    parser.add_argument("--weights", type=Path, help="use this yolov8l-face.pt instead of downloading it")
    parser.add_argument("--models-dir", type=Path, default=Path(__file__).resolve().parent.parent / "models")
    parser.add_argument("--force", action="store_true", help="replace an existing model")
    args = parser.parse_args()
    target = args.models_dir / NAME
    if target.exists() and not args.force:
        print(f"{target} already exists (use --force to replace it)")
        return
    if args.weights and not args.weights.is_file():
        sys.exit(f"{args.weights} not found")
    args.models_dir.mkdir(parents=True, exist_ok=True)
    # inside the models folder, so that the finished model is moved within one disk
    with tempfile.TemporaryDirectory(prefix=".export-", dir=args.models_dir) as tmp:
        weights = Path(tmp) / "yolov8l-face.pt"
        if args.weights:
            shutil.copy(args.weights, weights)
        else:
            print(f"downloading {URL} (88 MB)", flush=True)
            urllib.request.urlretrieve(URL, weights)
        check(weights)
        model = export(weights, Path(tmp))
        verify(model)
        if target.exists():
            shutil.rmtree(target)
        model.rename(target)
    print(f"created {target}")


if __name__ == "__main__":
    main()

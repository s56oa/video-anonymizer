# Video Anonymizer

[![Tests](https://github.com/s56oa/video-anonymizer/actions/workflows/tests.yml/badge.svg)](https://github.com/s56oa/video-anonymizer/actions/workflows/tests.yml)

[Slovensko](README.sl.md)

Obscures **vehicle license plates** and **human faces** in video. Built for Tesla Dashcam footage, but works with any video. Everything runs locally on Apple Silicon Macs, accelerated by the Neural Engine and VideoToolbox.

> **Detection is not perfect.** Small, distant or blurry plates and faces can be missed. Always watch the result before you publish it. This tool alone does not guarantee anonymity or GDPR compliance.

![The window with a drawn street scene: two license plates are pixelated and outlined](docs/images/window.png)

*The window with a drawn test scene, not real footage.*

## Features
- Two passes: slow detection runs once and is cached; changing how things are obscured then takes minutes, not hours.
- Tracking over the whole video fills gaps between detections and adds guard frames at both ends of a track.
- Pixelation or a solid black mask, with adjustable strength.
- Several cameras tiled in one frame (for example a 2x2 mosaic) are handled as independent streams.
- A desktop window for preview, labelling detections, comparing thresholds and rendering, in English and Slovenian.
- Fails loudly: if a detector breaks or the source is cut off, you get an error instead of a video that looks finished.
- Source metadata (location, device, recording time) and chapters are removed. Audio is copied **unchanged**, so speech stays in the video.

## Requirements
- A Mac with Apple Silicon (developed and tested on an M2 Pro, 16 GB, macOS 27)
- `ffmpeg` with `hevc_videotoolbox`, and `uv`: `brew install ffmpeg uv`
- A face model, created once with a script (below)

## Installation
```bash
git clone https://github.com/s56oa/video-anonymizer.git
cd video-anonymizer
uv sync
```

**Plate model:** downloaded automatically on first use.

**Face model:** not included, because it has its own licence terms ([below](#licence)). Create it once:
```bash
uv run scripts/export_face_model.py
```
The script downloads the weights (88 MB) from [akanametov/yolo-face](https://github.com/akanametov/yolo-face), checks that they are the known file and exports them to `models/`. It runs in its own environment with older libraries, because the export fails with current ones. The first run also downloads those.

## Usage
```bash
uv run video-anonymizer gui video.mp4               # desktop window
uv run video-anonymizer run video.mp4               # one camera
uv run video-anonymizer run video.mp4 --grid 2x2    # four cameras tiled in one frame
uv run video-anonymizer run folder/ -o output       # every video in a folder
uv run video-anonymizer run --help                  # all options
```
The result is `output/video_anon.mp4`. Try a short part first: `--start 100 --limit 20`.

Detection runs at about 4.7 frames per second on an M2 Pro at 2560x1920, roughly six times the length of a 30 fps video.

`--report DIR` writes anonymized preview frames. `--review-dir DIR` writes a review page with **unblurred** crops: never share that folder.

## Accuracy
Measured on one 331 s dashcam video with thresholds 0.55 (faces) and 0.6 (plates), labelled by one person: 228 of 247 labelled face tracks (92 %) and 330 of 336 labelled plate tracks (98 %) were real. How many faces and plates were missed has not been measured. The default thresholds are lower (0.25) and obscure more.

## Documentation
- [User guide](docs/user-guide.md)
- [Technical documentation](docs/tehnicna-dokumentacija.md) (in Slovenian): architecture, safeguards, algorithms, formats, measurements, limitations
- [TODO.md](TODO.md): open work
- [CONTRIBUTING.md](CONTRIBUTING.md): development, tests and translations
- [SECURITY.md](SECURITY.md): how to report a privacy problem
- [CHANGELOG.md](CHANGELOG.md): what changed

## Licence
The code of this project is under the MIT licence. This does not cover third-party software and models, which are not included in this repository:

| Component | Terms |
|---|---|
| Face model `yolov8l-face` | From [akanametov/yolo-face](https://github.com/akanametov/yolo-face) (GPL-3.0), based on Ultralytics YOLOv8 (AGPL-3.0 or a commercial licence). Treat it as copyleft. |
| Plate model `yolo-v9-s-608-license-plate-end2end` | Downloaded by [open-image-models](https://github.com/ankandrew/open-image-models) (code MIT). No terms are stated for the weights; YOLOv9 itself is GPL-3.0. |
| `ffmpeg` | Run as a separate program; the Homebrew build is GPL. |
| Python packages | Permissive licences (MIT, BSD, Apache-2.0 and similar); `tqdm` is partly MPL-2.0. |
| `ultralytics` (optional) | AGPL-3.0. Only for exporting the face model and for `bench/`. |

Check these terms before you redistribute the models or use them commercially. Details: [licences](docs/tehnicna-dokumentacija.md#licence-in-odvisnosti). This is not legal advice.

# User guide

[Slovensko](uporabniska-dokumentacija.md)

Video Anonymizer hides license plates and faces in videos. Your recordings never leave your computer. The internet is used only once, to download the plate model on first use.

> **Detection is not perfect.** Always check the result before you publish it ([Check before publishing](#check-before-publishing)).

## Contents
1. [Requirements](#requirements)
2. [Installation](#installation)
3. [Quick start](#quick-start)
4. [Using the window](#using-the-window)
5. [Using the command line](#using-the-command-line)
6. [Check before publishing](#check-before-publishing)
7. [Choosing thresholds](#choosing-thresholds)
8. [When hiding starts and ends](#when-hiding-starts-and-ends)
9. [Commands and options](#commands-and-options)
10. [Files on disk](#files-on-disk)
11. [Limitations you should know](#limitations-you-should-know)
12. [Troubleshooting](#troubleshooting)

## Requirements
- A Mac with Apple Silicon. Developed and tested on an M2 Pro with 16 GB of memory and macOS 27.
- `ffmpeg` with `hevc_videotoolbox` support, and `uv`. Install both with Homebrew: `brew install ffmpeg uv`.
- Disk space: the output video is about as large as the original.
- Time: detection handles about 4.7 frames per second, so it takes about 6 times the length of a 30 fps video. For a 331 s video at 2560×1920 it took 34 minutes, and creating the video about 2 more.

## Installation
In the project folder, run:
```bash
uv sync
```
This installs Python 3.13 and the libraries. Two models are also needed:

- **The plate model** is downloaded automatically on first use.
- **The face model** (`models/yolov8l-face-960x1280.mlpackage`) is created once:
  ```bash
  uv run scripts/export_face_model.py
  ```
  The script downloads the weights (88 MB) and the libraries for the export, checks the checksum of the weights and saves the model to `models/`.

The models have their own licence terms. Check them before you share the tool or the models, or use them commercially: [Licence](../README.md#licence).

## Quick start
In the window:
```bash
uv run video-anonymizer gui video.mp4
```

On the command line, for a video from one camera:
```bash
uv run video-anonymizer run video.mp4
```

If one picture holds four cameras (a 2×2 mosaic):
```bash
uv run video-anonymizer run video.mp4 --grid 2x2
```

The result is `output/video_anon.mp4`. Use `-o` to choose another folder.

## Using the window
```bash
uv run video-anonymizer gui
```
You can add a video and an output folder: `gui video.mp4 -o output`. The window and the command line share the stored detections, so the window also recognises those made with `run`.

Choose the language at the top right. The choice is remembered. The first time, the window uses the language of your system, or English if there is no translation.

### 1. Detection
Under *Cameras in the picture*, choose the layout. A wrong layout makes detection worse, so check it before a long run. Then choose:
- **Trial**: processes a short part, 20 seconds by default. It is stored in separate files (`video_poskus_anon…`) and does not overwrite the detections of the whole video.
- **Detect in the whole video**: takes longer, but you need it only once.

You see the remaining time while it works, and the computer stays awake. If you cancel, the unfinished detection is discarded.

### 2. Preview
Changes to the settings show at once on the selected frame.
- The strips below the picture show where in the video faces (red) and plates (yellow) are hidden. Click to jump there.
- The left and right arrows move by one frame, with Shift by 30.
- *Original* shows the picture without hiding.
- *Candidates* shows weaker detections that stay **visible**.

### 3. Labelling
Labelling tells you which thresholds suit your videos. On each card, decide whether the box really holds a face or a plate.

| Key | Meaning |
|---|---|
| `Y` (or `P`) | correct: it really is a face or a plate |
| `N` | wrong |
| `U` | clear the label |
| arrows | move between cards |

- Unlabelled **candidates** are shown first. For them, "correct" means they should be hidden but currently are not.
- If you are not sure, leave the card unlabelled.
- Keep *Random order* selected. The first few pages are then already a fair sample, and you do not have to label everything. About 5 pages of faces and 5 pages of plates are enough for a first estimate.
- Labels are saved as you go and stay valid when you change the thresholds.
- To take over labels from the HTML review, use *Import labels from the HTML review*. The file `video_anon_labels.json` must be in the folder `video_anon_report/`, and the button shows only while the window has no labels yet.

### 4. Thresholds
Click *Calculate*. For each threshold, the table shows how many real and how many wrong labelled spots would be hidden. *Use* applies a threshold. How to choose is described in [Choosing thresholds](#choosing-thresholds).

### 5. Creating the video
*Create anonymized video* uses the current settings. An existing file is replaced only after you confirm.

> The preview with *Original* on and the *Labelling* tab show **unblurred** pictures. They are not saved to disk, but do not share your screen at that time.

## Using the command line
The command line is in English only.

### 1. Look at the video
```bash
uv run video-anonymizer info video.mp4
```
Prints the resolution, frames per second, duration and whether there is audio.

### 2. Make a trial
Process 20 seconds from second 100 on and check the result:
```bash
uv run video-anonymizer run video.mp4 -o trial --start 100 --limit 20 --report trial
```

### 3. Process the whole video
```bash
caffeinate -i uv run video-anonymizer run video.mp4 -o output --report output
```
`caffeinate -i` keeps the computer awake. If you stop it with Ctrl-C or it fails, no partial video is left behind.

### 4. Process a folder
```bash
uv run video-anonymizer run folder/with/videos -o output
```
- All `.mp4`, `.mov`, `.mkv` and `.m4v` files are processed, including those in subfolders. Subfolders are kept in the output.
- Finished videos are **skipped**, so you can continue an interrupted folder with the same command.
- If one video fails, the next one is processed. The failed ones are listed at the end and the exit code is 1.
- Options such as `--grid` apply to every video in the folder.

### Changing settings without detecting again
Detections are stored and reused, so you get a new version of the same video without a long wait (about 2 minutes for a 331 s video):
```bash
uv run video-anonymizer run video.mp4 -o output --mode mask --overwrite
```
The command line does **not remember** settings. Repeat everything that is not a default each time, including `--grid` and the thresholds. It does not take over settings from the window either.

A new detection is needed if you change:
- the input file, `--start` or `--limit`,
- `--grid`, `--detect-every`, `--backend` or `--plate-backend`,
- a threshold to a value **lower** than the lowest one stored. That is the lower of `--weak-conf` and the threshold of the first detection, so 0.10 with the default settings.

## Check before publishing
Always watch the whole finished video. A report and a review for labelling help with that.

### Report (`--report`)
The folder `video_anon_report/` contains:
- `frame_….jpg`: every 60th frame, **already anonymized**, with boxes drawn on it. A red box is a face, a yellow one a plate. A thick box is a detection, a thin one (marked `held`) a frame filled in between or next to detections. `FACE #3 0.47` means a face, track number 3, confidence 0.47.
- `report.json`: a list of all tracks with camera, time and confidence.

The preview frames are anonymized just like the video, so something may be left visible on them too. Check them before sharing.

### HTML review (`--review-dir`): not for sharing
Most of this is easier in the [window](#3-labelling). The HTML review is useful if you want to label in a browser.
```bash
uv run video-anonymizer run video.mp4 -o output --report output --review-dir private --overwrite
```
This creates `private/video_anon_review_PRIVATE/review_UNBLURRED.html` with crops of the **original, unblurred** pictures. Keep it apart from the output and never send it to anyone.

- Mark cards *Correct* or *Wrong*. The labels are kept in the browser.
- *Export labels (JSON)* downloads `video_anon_labels.json`.
- Cards marked CANDIDATE are not hidden. Cards marked REMOVED were dropped by `--min-hits`.
- Choose the language in the menu at the top.
- Cameras are numbered from 0 here and from 1 in the window.

## Choosing thresholds
Detection makes two kinds of mistakes:
- **missed**: a face or plate stays visible,
- **unnecessary**: something that is neither a face nor a plate is hidden.

For privacy, a miss is worse, so the default thresholds are low (0.25). A **lower threshold** hides more and causes more unnecessary hiding. A **higher threshold** hides less.

### In the window
1. Label a sample of candidates and some hidden tracks.
2. In *Thresholds*, click *Calculate*.
3. Choose the highest threshold that still hides every real spot, or a lower one if there is little unnecessary hiding.
4. Check the effect in *Preview*.

### With the `tune` command
1. Run `run` with `--report` and `--review-dir`, label 100 to 300 cards and export the labels.
2. Run:
   ```bash
   uv run video-anonymizer tune output/video_anon_report/report.json video_anon_labels.json
   ```
3. The first table shows how many real and wrong tracks a higher threshold would lose. It suggests the highest threshold that loses no track labelled correct.
4. If you labelled candidates, the second table shows how many real and wrong tracks a lower threshold would add.

`tune` is an approximation, because it does not build the tracks again. The window is more exact.

### Candidates below the threshold
Candidates are detections with a confidence from 0.25 up to the chosen threshold that stay mostly visible. They show what you lose with that threshold. **With the default thresholds of 0.25 there are none**; they appear when you raise a threshold. In the HTML review, `--candidate-min-conf` changes the lower limit.

### What labels do not tell you
Labels cover only what the detector noticed at least weakly. A face or plate it never found shows up nowhere. You can find those only by watching the video.

### Experience with the sample video
On a 331 s mosaic with thresholds 0.55 (faces) and 0.6 (plates), 92 % of the labelled hidden face tracks (228 of 247) and 98 % of the plate tracks (330 of 336) were real. Higher thresholds would already lose real ones. This holds for one video and one person labelling. How much was missed has not been measured yet.

## When hiding starts and ends
The detector often notices a target a little late or loses it too early. Hiding is therefore extended at both ends:
1. **Up to weak detections.** If the detector still saw the target partly (confidence between `--weak-conf` and the threshold), hiding reaches that detection, but at most `--max-missed` frames away.
2. **By a safety margin.** Another `--lead` frames before the start and `--tail` frames after the end are added, 5 each by default.

Number of hidden boxes on the sample video (331 s, thresholds 0.55 and 0.6):

| `--lead` / `--tail` | Faces | Plates |
|---|---|---|
| 5 / 15 | 15,633 | 27,281 |
| **5 / 5 (default)** | **9,133** | **18,459** |
| 2 / 3 | 5,883 | 14,000 |
| 0 / 0 | 2,633 | 9,540 |

If hiding lingers too long, lower `--tail`; if it starts too early, lower `--lead`. A smaller margin raises the risk that a target is visible for a moment at the start or end. If privacy matters more than looks, raise the values.

## Commands and options

### `info <file|folder>`
Prints the properties of videos.

### `gui [file]`
Opens the window. Options: `-o`/`--output` (default `output`) and `--models-dir` (default `models`).

### `run <file|folder>`

**Input and output**

| Option | Default | Meaning |
|---|---|---|
| `-o`, `--output` | `output` | Output folder. |
| `--grid CxR` | `1x1` | Layout of cameras in the picture: columns x rows. |
| `--overwrite` | no | Replaces existing results. |
| `--start`, `--limit` | 0, to the end | Start and length of processing in seconds. |
| `--bitrate` | as source | Output bit rate in bits per second. |

**Hiding**

| Option | Default | Meaning |
|---|---|---|
| `--mode` | `pixelate` | `pixelate` or `mask` (black mask, stronger). |
| `--cells` | `6` | Number of blocks across the longer side of a box. Fewer blocks hide more. |
| `--pad` | `0.25` | Margin around the box as a share of its size. |

**Detection and thresholds**

| Option | Default | Meaning |
|---|---|---|
| `--face-conf` | `0.25` | Lowest confidence for a face. |
| `--plate-conf` | `0.25` | Lowest confidence for a plate. |
| `--weak-conf` | `0.10` | Detections from this value up to the threshold only extend an existing track. A value not below the thresholds turns this off. |
| `--detect-every` | `1` | Detect on every N-th frame. Faster, but finds noticeably less. |
| `--redetect` | no | Detects again even if detections are stored. |
| `--backend` | `native` | How the face model runs: `native` (Neural Engine, fastest), `coreml` or `cpu`. The last two need an ONNX model. `cpu` applies to plates too. |
| `--plate-backend` | `coreml` | How the plate model runs: `coreml` or `cpu`. |
| `--models-dir` | `models` | Folder with the face model. |

**Tracking**

| Option | Default | Meaning |
|---|---|---|
| `--max-missed` | `15` | Longest gap between detections, in frames, that is still hidden as one track. Also limits the extension by weak detections. |
| `--lead`, `--tail` | `5`, `5` | Margin before the start and after the end, in frames. |
| `--min-hits` | `1` | Drops tracks with fewer detections. **A value of 2 removed real plates and faces on the sample.** |
| `--solo-conf` | `0.5` | A track that `--min-hits` would drop is kept if it has a detection with this confidence. |

**Report and review**

| Option | Default | Meaning |
|---|---|---|
| `--report FOLDER` | no | Writes a report and anonymized preview frames. |
| `--report-every` | `60` | Distance between preview frames, in frames. |
| `--review-dir FOLDER` | no | Writes the **unblurred** HTML review. Needs `--report`. |
| `--report-max-crops` | `600` | Most tracks in the HTML review, chosen evenly by confidence. |
| `--candidate-min-conf` | `0.25` | Lowest confidence of candidates in the HTML review. |
| `--report-max-candidates` | `200` | Most candidates of each kind (faces, plates). |

### `tune <report.json> <labels.json>`
Suggests thresholds from your labels. `--min-precision` (default `0.7`) sets what share of the tracks added by a lower threshold must be real.

## Files on disk
For `video.mp4` with `-o output --report output --review-dir private`:

| Path | Content | Sharing |
|---|---|---|
| `output/video_anon.mp4` | anonymized video | after checking |
| `output/video_anon_report/` | report and anonymized preview frames | after checking |
| `output/video_anon.detections.npz` | stored detections (boxes only, no pictures) | not needed |
| `output/video_anon.project.json` | settings and labels from the window (no pictures) | not needed |
| `output/video_poskus_anon…` | files of a trial from the window | not needed |
| `private/video_anon_review_PRIVATE/` | **unblurred** crops | **never** |

Do not delete `.detections.npz` if you may still change the settings, or detection has to run again. `.project.json` holds your labels.

About the finished video:
- The resolution is kept and audio is copied unchanged. A video with a variable frame rate is converted to a constant one with the same duration.
- Original metadata, such as location, device and recording time, and chapters are removed.
- **The file name** comes from the original and can reveal a date or place. Rename it before publishing if needed.

## Limitations you should know
- **Something may stay visible.** Mostly small and distant plates (around 15 pixels) and small, blurry faces are missed.
- **Some things are hidden unnecessarily**, such as parts of buildings or wheels.
- **Audio is not anonymized.** Speech stays in the video.
- **Pixelation is weaker than a mask.** Use `--mode mask` for sensitive videos.
- **An interrupted detection starts from the beginning.** Nothing is saved in between.
- **The tool alone does not ensure GDPR compliance.** A person still has to check the result.
- **Less tested:** audio, rotated videos (for example from a phone) and variable frame rates were tested only on synthetic clips. Of several data streams, only picture and audio are kept.

## Troubleshooting

| Message or problem | What to do |
|---|---|
| `face model not found` | Create the face model: `uv run scripts/export_face_model.py`. |
| `No module named 'cv2'` | Run `uv sync --reinstall-package opencv-python-headless`. |
| `skipped, … exists` | The result already exists. Add `--overwrite` to replace it. |
| `was made from another video`, or "data of another video" in the window | The output folder holds the result of another video with the same name, or of an older version of this one. Choose another folder with `-o`. |
| `INCOMPLETE: the last …s` | The end of the video could not be read; the original is probably cut off. The result covers only the part that was read. |
| `plate detector failed` | The plate model failed. Processing stops on purpose, so that no video with visible plates is made. Try `--plate-backend cpu`. |
| `detections cache not reusable` | Not an error. The changed settings need a new detection, which starts by itself. If you did not want that, stop it with Ctrl-C and check the options. |
| `frame count mismatch` | The video could not be read the same way as during detection. No result was made. Run with `--redetect`. |
| `ffmpeg decode failed` or `ffmpeg encode failed` | The cause is printed above the message. Check that `ffmpeg -encoders` lists `hevc_videotoolbox`. If the video has audio, its format may be the cause: not every one can be copied into `.mp4`. |
| Cards in the window show "Loading …" for long | A page usually loads in 2 to 3 seconds; it can take longer during detection. |
| No candidates in the window | The threshold is at the lower limit of 0.25. Candidates appear when you raise it. |
| A threshold cannot be lowered in the window | Lower detections are not stored. A new detection is needed. |
| Processing is slow | This is expected. Use a short part for trials. |

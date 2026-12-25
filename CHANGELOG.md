# Changelog

Versions follow [Semantic Versioning](https://semver.org). Until 1.0, options and file formats may change between minor versions.

## 0.1.0 (unreleased)
First public version.

### Features
- Hides license plates and faces in video files and folders, accelerated on Apple Silicon.
- Detection runs once and is stored, so settings can be changed without detecting again.
- Tracking over the whole video, with a margin before and after each detection.
- Pixelation or a solid mask, several cameras in one picture (`--grid`), audio copied unchanged.
- Desktop window for preview, labelling, comparing thresholds and creating the video, in English and Slovenian.
- Report with anonymized preview frames and an optional private review page.
- Source metadata and chapters are removed from the output.
- `scripts/export_face_model.py` prepares the face model.

### Known limitations
- Small, distant or blurry faces and plates can be missed. How many has not been measured.
- Speech in the audio is not anonymized.
- An interrupted detection starts from the beginning.
- Runs only on Macs with Apple Silicon. Tested on one machine (M2 Pro, macOS 27).

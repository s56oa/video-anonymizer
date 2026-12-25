---
name: tune-detection
description: Tune detection thresholds, lead/tail and weak-conf for the Video Anonymizer using the label-review workflow (HTML review, labels.json, `tune`, candidate cards). Use when the user asks about too many false blurs, missed plates/faces, thresholds, recall/precision, or what to do with the labels file.
---

# Tune detection with labelled tracks

Reply in Slovenian. Read `docs/uporabniska-dokumentacija.md` ("Nastavljanje pragov", "Kandidati pod pragom") for the user-facing wording.

The desktop window (`uv run video-anonymizer gui <file> -o output`) does the whole loop without exports: label in *Označevanje*, compare thresholds in *Ocena pragov* (re-plans per threshold, more exact than `tune`). Prefer it; the HTML + `tune` route below still works. Its labels live in `output/<name>_anon.project.json` (anchors, not track ids; read-only for you). Cards come in a fixed pseudo-random order, so labelling only the first pages of a filter is still a fair sample: about 5 pages (120 cards) each of face and plate candidates is enough for a first decision. Keep the sort on the default order for that. For window problems use the `gui-window` skill.

**Reading *Ocena pragov*:** cards never go below 0.25 (`candidate_min_conf`), so thresholds of 0.25 and lower always seem to hide everything, real and false alike. That is no evidence for them: the false ones they would add were never labelled. Compare only rows from 0.25 up, and weigh the extra hidden boxes. To label below 0.25 the candidate limit has to be lowered first.

## The loop
1. Render with a report and a private review: `uv run video-anonymizer run <file> -o output --grid 2x2 <thresholds> --report output --review-dir zasebno --overwrite` (re-render from the cached detections takes ~2 min; ask before `--overwrite`).
2. User opens `zasebno/<name>_anon_review_PRIVATE/review_UNBLURRED.html`, marks cards Pravilno/Napačno (labels live in the browser's localStorage until exported) and clicks "Izvozi oznake (JSON)". The file lands in Downloads; ask the user for its path (do not browse their Downloads folder beyond finding the one `*_labels.json`).
3. `uv run video-anonymizer tune <output>/<name>_anon_report/report.json <labels.json> [--min-precision 0.7]`.

## Reading the result
- Cards shown: tracks above the threshold (precision side) and, with `--review-dir`, **candidate cards** = detections between `--candidate-min-conf` (0.25) and the threshold that the plan does not hide (recall side). Candidates use keys `cand:<kind>:<stream>:<id>`.
- Table 1 per kind: raising the threshold to T loses N correct labelled tracks and removes M false ones; the suggestion is the highest cutoff that loses no correct labelled track (face value includes +0.03 for the native face model).
- Candidate table: lowering the threshold to T adds real/false labelled candidates; the suggestion is the lowest T whose added tracks are at least `--min-precision` real.
- All numbers are track-level and sample-based. They do not measure objects the detectors never found, and the labeller sees 128 px crops. State that when presenting numbers.
- Check `key` counts: tracks labelled vs total; unlabelled cards mean "unsure", not "false".

## Guidance learned on this project
- On the 331 s sample at 0.55/0.6: faces 228 correct / 19 false, plates 330 / 6; false blurs were only 6.7 % / 1.3 % of labelled obscured frames, so a stricter threshold would mostly lose real targets.
- `--min-hits 2` would have dropped ~187 real faces and ~189 real plates: fast targets fragment into one-detection tracks. Keep `--min-hits 1` unless labels show otherwise (`tune` reports how many correct tracks the filter already dropped).
- `--lead`/`--tail` (default 5/5) are guard frames beyond the earliest/latest evidence; weak detections (`--weak-conf` 0.10 up to the threshold) extend a track at both ends. Shorter lead/tail = less obscured empty background but less safety margin; there is no ground truth for the margin, so it is a trade-off the user decides. Lowering `--weak-conf` below the cached floor needs a new detect pass.
- Changing thresholds only needs a re-render when the new values are not lower than the cached floors.

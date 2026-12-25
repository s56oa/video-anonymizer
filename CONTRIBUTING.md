# Contributing

## Never share real people's data
Do not attach or commit videos, frames, crops, `*_review_PRIVATE/` folders or anything else that shows real faces or license plates. Reproduce problems with a synthetic clip, as the tests do, or describe them in words. File names of recordings can reveal a date and place, so leave those out too.

## Setup and tests
```bash
uv sync
uv run pytest -q
```
The tests need no models. End-to-end tests need `ffmpeg` with `hevc_videotoolbox` and are skipped without it. GitHub Actions runs the tests on every pull request, but skips those that encode video, because VideoToolbox hangs on its virtual Macs. Run all of them on your own Mac before you open a pull request.

After a change to the desktop window, also click through the real window: `.claude/skills/gui-window/` has a script for that and the known pitfalls.

## Guidelines
- Reliability comes before speed. A change must never turn a detector or decoding failure into a video that looks finished; the safeguards are listed in `CLAUDE.md` under "Invariants" and tested in `tests/test_robustness.py`.
- Code, identifiers and comments are in English. The technical documentation is in Slovenian.
- When you change an option, default or file format, update `README.md`, `README.sl.md` and both user guides in `docs/`.
- `bench/` needs `uv sync --group bench`, which installs the AGPL-licensed `ultralytics`. Do not import it from `src/`.

## Translations
The texts of the window and of the HTML review are in `src/video_anonymizer/locales/`, one JSON file per language. To add a language, copy `en.json` to `<code>.json` (for example `de.json`) and translate the values. Keep the `{placeholders}` and the `[K]` keyboard keys, and set `_name` and `_locale`. The new language then appears in the menus by itself, and `uv run pytest -q tests/test_i18n.py` reports missing texts. Be precise with texts that say what is hidden and what is not: a wrong word there can cost somebody their privacy.

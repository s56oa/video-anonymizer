---
name: gui-window
description: Change, debug or verify the Video Anonymizer desktop window (pywebview; src/video_anonymizer/gui). Use when the user reports that something in the window does not work, or before calling any change to index.html, session.py or app.py done.
---

# Work on the desktop window

Reply in Slovenian. Page texts and messages live in `src/video_anonymizer/locales/*.json`: add each new one in every language. Design rules are in `CLAUDE.md` (Architecture, `gui/`).

## Rules
- The user may have the window open while labelling. Never kill or restart it and never write to their `output/*.project.json`: a page change reaches them only after they reopen the window, so tell them to.
- Work on a copy: put `<stem>_anon.detections.npz` and `<stem>_anon.project.json` in a scratch folder and pass that as the output folder. Delete the copy afterwards. Screenshots of the window show unblurred faces and plates: scratch folder only.
- Reproduce a reported bug before fixing it. "Nothing loads" has meant dead tabs (no click handler) and a request backlog (fast paging), not a backend error.

## Verify
1. `uv run pytest -q tests/test_gui_page.py tests/test_gui_session.py tests/test_i18n.py` (handlers exist, script compiles, paging drops old requests, session logic).
2. The real window with real mouse events. Unit tests passed while the tabs were dead, and once while the whole script failed to compile:
   `uv run python .claude/skills/gui-window/scripts/drive_window.py <video> <scratch-output-copy>`
   It opens its own window, clicks through labelling (normal and fast paging, back, leaving the tab while loading, one label, every language) and exits 1 on a failed check. Extend `scenario()` for the change at hand; `click(selector)` sends an AppKit mouse event, `js(code)` only reads state. Do not call page functions through `js`: that hides missing handlers.

## Pitfalls
- All page script shares one scope: a second `let` with the same name kills the whole page. Symptom from `js`: `Can't find variable: $`.
- Every labelling crop costs one ffmpeg frame decode (about 0.3 s, 24 per page, 2 s per page with 4 in parallel). Anything that requests frames needs a limit and a way to drop stale requests.
- Do not compute overlay positions from `clientWidth`: it is 0 while the tab is hidden.
- The language menu is a native popup: synthetic clicks cannot open it, so the script sends its `change` event instead. Say so when reporting what was tested.
- Tests and scripts must pass their own `config` to `app.create`, or they overwrite the user's choice of language.
- `apply(state)` runs after open, import and finished jobs, not only for a new video.
- Not covered by any test so far: the file and folder dialogs, a full-length render started from the window.

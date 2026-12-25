---
name: publish-check
description: Pre-publication checklist for putting this project on GitHub or sharing it (licences, unblurred personal data, ignored files, MIT feasibility). Use when the user wants to publish, open-source, push to GitHub, share a folder, or asks about licences/dependencies.
---

# Publish / share checklist

Reply in Slovenian. This is engineering guidance, not legal advice; say so.

## 1. Never publish real people's data
These contain real faces/plates and must stay out of a repo and out of shared folders: `sample_videos/`, `output/` (videos, reports, `.detections.npz`), `zasebno/` and every `*_review_PRIVATE/`, `review_UNBLURRED.html`, `weak_tracks_UNBLURRED.jpg` (old name), `*.project.json` and exported `*_labels.json` (harmless alone, but keyed to those reviews). `.gitignore` already lists them; verify with `git status` / `git check-ignore -v <path>` after `git init`. Preview frames in `*_report/frame_*.jpg` are anonymized but still derived from the footage: share only after reviewing them.

## 2. Personal info in the tree
`grep -rIn -E "/Users/|@|$(whoami)" --include="*.py" --include="*.md" --include="*.toml" .` (excluding `.venv`, `models`, `output`, `sample_videos`, `zasebno`). Also check `CLAUDE.md` and `docs/` for absolute paths.

## 3. Licences (details in docs/tehnicna-dokumentacija.md#licence-in-odvisnosti)
- Runtime dependencies (coremltools BSD, numpy BSD, onnxruntime MIT, open-image-models MIT, opencv-python-headless Apache-2.0, pillow MIT-CMU, pywebview BSD, plus permissive transitive ones; tqdm is MPL-2.0) allow publishing the project's own code under MIT.
- Model weights are not in the repo and have their own terms: face weights derive from Ultralytics (repo GPL-3.0, upstream AGPL-3.0; WIDER FACE terms unchecked); plate weights have no stated terms and a YOLOv9 (GPL-3.0) lineage. Do not commit weights; document where users get them and under which terms.
- `bench/bench.py` and `bench/review.py` import the AGPL `ultralytics` package: both are marked as such in their header; keep that. `faces2.py`/`profile.py` do not import it.
- `ffmpeg` is only run as a subprocess (Homebrew build is GPL); do not bundle it.
- The user chose MIT and adds the `LICENSE` file on GitHub themself; do not create it.

## 4. Repo hygiene
- Untracked files that are not part of the project must not slip in: list `git status --short` and add by explicit path, never `git add -A`.
- Commits up to 2026-12-25 carry the author's private e-mail, and old versions contain sample file names with a place. Prefer publishing one fresh commit from a separate branch with the GitHub `noreply` address, and keep the local history local:
  ```bash
  git branch public "$(git -c user.name='<name>' -c user.email='<id+login>@users.noreply.github.com' commit-tree 'main^{tree}' -m 'Initial public release')"
  git push <remote> public:main
  ```
  Afterwards `git log --format='%ae %ce' public` must show only the noreply address. `commit-tree` does not touch the working tree. New work must then continue on top of `public`: never push or merge the old `main`. Pushing is always the user's explicit decision.
- The GitHub repository must be created empty (no README, licence or .gitignore), otherwise the first push is rejected. `LICENSE` is added after it.
- Run `uv run pytest -q` in a clean copy of the tracked files, and make sure `uv.lock` is committed.
- Repository: `https://github.com/s56oa/video-anonymizer` (the user creates it empty). They were given steps for a GPG signing key; `git commit-tree` ignores `commit.gpgsign`, so sign the clean commit with `-S` and check it with `git verify-commit public`. Before pushing, show them what becomes public (also `CLAUDE.md`, `TODO.md`, `.claude/skills/`; they were told and have not objected).
- Keep the disclaimer that detection is imperfect and does not guarantee GDPR compliance.
- After the first push: check in the CI run whether the end-to-end tests ran or were skipped (warning about the HEVC encoder); enable private vulnerability reporting, which `SECURITY.md` relies on. Before a release run all tests on this Mac, set the date in `CHANGELOG.md` and keep the version equal in `pyproject.toml` and `__init__.py`.
- Pictures in the docs (`docs/images/`) come only from drawn scenes, never from real footage, not even anonymized.

---
name: publish-check
description: Checklist for pushing this project to its public GitHub repository, making a release, or sharing files from it (unblurred personal data, private history, licences, CI). Use when the user wants to publish, push, release a new version, share a folder, check the state on GitHub, or asks about licences/dependencies.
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
- Own code is MIT (`LICENSE`, added by the user).

## 4. Commit and push
The project is public: `https://github.com/s56oa/video-anonymizer`.
- Work on the local branch `public`; push with `git push origin public:main`. The local branch `main` is the old private history (private e-mail, sample names with places): never push, merge or cherry-pick from it.
- A push cannot really be taken back: commit and push only after the user's explicit yes, each time. Show them what is new in public, including `CLAUDE.md`, `TODO.md` and `.claude/skills/`.
- Untracked files that are not part of the project must not slip in: look at `git status --short` and add by explicit path or `git add -u`, never `git add -A`.
- Before pushing: `git log --format='%h %ae %ce %G?' origin/main..public` must show only noreply addresses (GitHub's or the attribution's) and `G`. Signing uses the user's GPG key and may open a passphrase window for them.
- If the user edited something on GitHub, `git fetch` and `git merge --ff-only origin/main` first. Force pushes and deletion of `main` are blocked by a ruleset on purpose.
- Pictures in the docs (`docs/images/`) come only from drawn scenes, never from real footage, not even anonymized.
- Keep the disclaimer that detection is imperfect and does not guarantee GDPR compliance.

## 5. CI
- Check with `gh run list --limit 3` and `gh run view <id>`. The tests that encode video are skipped there on purpose (`SKIP_VIDEOTOOLBOX=1`: ffmpeg with VideoToolbox hung on GitHub's virtual Macs), so a green run does not cover them: run `uv run pytest -q` on this Mac before every push that touches code.
- "The job was not acquired by Runner" means that GitHub had no free Mac: `gh run rerun <id>`.

## 6. Release
1. All tests pass on this Mac.
2. Same version in `pyproject.toml` and `src/video_anonymizer/__init__.py`, then `uv lock`; date and entries in `CHANGELOG.md`.
3. Show the user the release text and get their yes.
4. Commit, push, wait for green CI on that commit.
5. `git tag -s v<version> -m "..."`, `git push origin v<version>`, `gh release create v<version> --verify-tag --prerelease --title ... --notes-file ...` (0.1.0 was a pre-release; ask when to drop that flag).
6. Check that the commit and tag are Verified and the release page opens. Never move a published tag: make a new version.

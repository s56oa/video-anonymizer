"""Suggest detection thresholds from a report.json and the labels exported from review_UNBLURRED.html.

Track-level approximation: a track "survives" a confidence threshold T iff its max_conf >= T. This measures false
blurs (labelled-wrong tracks that would be dropped) against correct tracks lost; it cannot measure objects the
detectors never found (recall). Re-run the pipeline with the chosen values to confirm.

Candidate cards (`cand:` keys; detections below the threshold that the plan does not hide) measure the other side:
labelling them tells what lowering the threshold to T would add (real targets) and cost (false blurs), again at track
level with T applied to the candidate's best confidence.
"""
import json
from pathlib import Path

FACE_OFFSET = 0.03  # detectors.NATIVE_CONF_OFFSET: the native face model runs at conf - 0.03 (not imported: heavy deps)


def _candidates(out: list[str], kind: str, crows: list, n_good: int, min_precision: float) -> None:
    true = [c for c, ok in crows if ok]
    false = [c for c, ok in crows if not ok]
    out.append(f"   -- candidates below the threshold, currently NOT obscured: {len(true)} real, {len(false)} false labelled "
               f"(vs {n_good} labelled correct tracks above it)")
    if not crows:
        return
    confs = sorted({round(c["max_conf"], 2) for c, _ in crows}, reverse=True)
    if len(confs) > 14:
        confs = [confs[round(i * (len(confs) - 1) / 13)] for i in range(14)]
    out.append("   lower to   +real tracks   +false tracks   precision of added   false frames added")
    best = None
    for t in confs:
        added = [(c, ok) for c, ok in crows if c["max_conf"] >= t]
        tp = sum(1 for _, ok in added if ok)
        fp = len(added) - tp
        prec = tp / len(added)
        frames = sum(c["detected_frames"] for c, ok in added if not ok)
        out.append(f"   {t:<9.2f} {tp:>12} {fp:>15} {prec:>19.0%} {frames:>20}")
        if prec >= min_precision and tp > 0:
            best = (t, tp, fp)
    flag = "--face-conf" if kind == "face" else "--plate-conf"
    if best:
        t, tp, fp = best
        shown = f"{t + FACE_OFFSET:.2f} (with the native face model; its internal cutoff is conf-0.03)" if kind == "face" else f"{t:.2f}"
        out.append(f"   suggestion: {flag} {shown} would add {tp} real vs {fp} false labelled tracks "
                   f"(lowest cutoff whose added tracks are >= {min_precision:.0%} real)")
    else:
        out.append(f"   suggestion: keep the current threshold; no cutoff adds tracks that are >= {min_precision:.0%} real")


def tune(report_json: Path, labels_json: Path, min_precision: float = 0.7) -> str:
    rep = json.loads(report_json.read_text())
    labels = json.loads(labels_json.read_text())["labels"]
    tracks = {t["key"]: t for t in rep["tracks"]}
    cands = {c["key"]: c for c in rep.get("candidates", [])}
    out = []
    for kind in ("face", "plate"):
        rows = [(tracks[k], v == "true") for k, v in labels.items() if k in tracks and tracks[k]["kind"] == kind]
        good = [t for t, ok in rows if ok]
        bad = [t for t, ok in rows if not ok]
        out.append(f"== {kind}: {len(good)} correct, {len(bad)} false labelled tracks")
        lost_hits = [t for t in good if t.get("dropped")]
        out.append(f"   min-hits rule already dropped {len(lost_hits)} correct and "
                   f"{sum(1 for t in bad if t.get('dropped'))} false of these"
                   + (" -> LOWER --solo-conf or use --min-hits 1: correct targets are left unobscured!" if lost_hits else ""))
        good = [t for t in good if not t.get("dropped")]
        bad = [t for t in bad if not t.get("dropped")]
        crows = [(cands[k], v == "true") for k, v in labels.items() if k in cands and cands[k]["kind"] == kind]
        if not rows:
            if crows:
                _candidates(out, kind, crows, 0, min_precision)
            continue
        bad_frames = sum(t["detected_frames"] + t["coasted_frames"] for t in bad)
        out.append(f"   false tracks cost {bad_frames} obscured frames in total (labelled sample only)")
        out.append("   conf>=   correct lost   false dropped   false frames saved")
        confs = sorted({round(t["max_conf"], 2) for t, _ in rows})
        if len(confs) > 14:  # keep the table readable
            confs = [confs[round(i * (len(confs) - 1) / 13)] for i in range(14)]
        best = 0.0
        for c in [0.0] + confs:
            lost = sum(1 for t in good if t["max_conf"] < c)
            dropped = [t for t in bad if t["max_conf"] < c]
            saved = sum(t["detected_frames"] + t["coasted_frames"] for t in dropped)
            out.append(f"   {c:<8.2f} {lost:>12} {len(dropped):>15} {saved:>20}")
            if lost == 0:
                best = c
        flag = "--face-conf" if kind == "face" else "--plate-conf"
        if best > 0:
            shown = f"{best + FACE_OFFSET:.2f} (native face model; its internal cutoff is conf-0.03)" if kind == "face" else f"{best:.2f}"
            out.append(f"   suggestion: {flag} {shown} drops no correct labelled track "
                       f"(highest cutoff below the weakest correct labelled track)")
        else:
            out.append("   suggestion: keep the current threshold; every higher one loses a correct labelled track")
        short = [t for t in bad if t["detected_frames"] <= 2]
        out.append(f"   {len(short)} of {len(bad)} false tracks lasted <=2 detected frames (a min-hits rule would drop these, "
                   f"but also {sum(1 for t in good if t['detected_frames'] <= 2)} correct ones; not implemented in the pipeline)")
        if crows:
            _candidates(out, kind, crows, len(good), min_precision)
    return "\n".join(out)

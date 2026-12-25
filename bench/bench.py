"""Compare plate/face detectors on pre-extracted tile frames. Usage: bench.py <frames_dir> <out_dir>"""
# Optional development script: imports `ultralytics`, which is licensed under AGPL-3.0.
import glob, json, sys, time
from pathlib import Path
import cv2, numpy as np

frames_dir, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
out_dir.mkdir(exist_ok=True, parents=True)
files = sorted(glob.glob(str(frames_dir / "*.jpg")))
imgs = [cv2.imread(f) for f in files]
cams = [Path(f).name.split("_")[0] for f in files]
print(len(imgs), "frames")

def plate_models():
    from open_image_models import LicensePlateDetector
    import inspect
    for name in ["yolo-v9-s-608-license-plate-end2end", "yolo-v9-t-640-license-plate-end2end"]:
        for prov, label in [(["CPUExecutionProvider"], "cpu"), (["CoreMLExecutionProvider", "CPUExecutionProvider"], "coreml")]:
            try:
                det = LicensePlateDetector(detection_model=name, providers=prov)
            except Exception as e:
                print("skip", name, label, e); continue
            def run(img, det=det):
                return [(r.bounding_box.x1, r.bounding_box.y1, r.bounding_box.x2, r.bounding_box.y2, r.confidence) for r in det.predict(img)]
            yield f"plate:{name.split('-license')[0]}:{label}", run

def face_models():
    from ultralytics import YOLO
    for w in ["yolov8n-face", "yolov8l-face"]:
        m = YOLO(f"models/{w}.pt")
        for dev in ["mps", "cpu"]:
            def run(img, m=m, dev=dev):
                r = m.predict(img, imgsz=1280, conf=0.25, device=dev, verbose=False)[0]
                return [(*b[:4].tolist(), float(c)) for b, c in zip(r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy())]
            yield f"face:{w}@1280:{dev}", run
    yn = cv2.FaceDetectorYN.create("models/yunet.onnx", "", (1280, 960), 0.6, 0.3, 5000)
    def run_yn(img):
        yn.setInputSize((img.shape[1], img.shape[0]))
        _, f = yn.detect(img)
        return [] if f is None else [(x, y, x + w, y + h, s) for x, y, w, h, *_, s in f]
    yield "face:yunet:cpu", run_yn

gen = plate_models() if sys.argv[3] == "plates" else face_models()
results = {}
for name, run in gen:
    try:
        run(imgs[0]); run(imgs[0])  # warmup
        t0 = time.perf_counter(); dets = [run(im) for im in imgs]; dt = time.perf_counter() - t0
    except Exception as e:
        print("FAIL", name, repr(e)[:200]); continue
    per_cam = {c: sum(len(d) for d, cc in zip(dets, cams) if cc == c) for c in sorted(set(cams))}
    frames_with = sum(1 for d in dets if d)
    results[name] = dict(ms_per_frame=1000 * dt / len(imgs), total=sum(len(d) for d in dets), frames_with=frames_with, per_cam=per_cam, dets=dets)
    print(f"{name}: {1000*dt/len(imgs):.1f} ms/frame, {results[name]['total']} dets in {frames_with} frames, {per_cam}", flush=True)
json.dump(results, open(out_dir / f"{sys.argv[3]}.json", "w"))

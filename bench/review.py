"""Build contact sheets of detection crops for visual review. Usage: review.py <frames_dir> <out_dir>"""
# Optional development script: imports `ultralytics`, which is licensed under AGPL-3.0.
import glob, sys
from pathlib import Path
import cv2, numpy as np
from ultralytics import YOLO
from open_image_models import LicensePlateDetector

fd, out = Path(sys.argv[1]), Path(sys.argv[2]); out.mkdir(exist_ok=True)
files = sorted(glob.glob(str(fd / "*.jpg")))
imgs = [cv2.imread(f) for f in files]
names = [Path(f).stem for f in files]

def y8(w):
    m = YOLO(f"models/{w}.pt")
    return lambda im: [(*b[:4], c) for b, c in zip(*[x.cpu().numpy() for x in (lambda r: (r.boxes.xyxy, r.boxes.conf))(m.predict(im, imgsz=1280, conf=0.25, device="mps", verbose=False)[0])])]
yn = cv2.FaceDetectorYN.create("models/yunet.onnx", "", (1280, 960), 0.6, 0.3, 5000)
def yunet(im):
    _, f = yn.detect(im); return [] if f is None else [(x, y, x + w, y + h, s) for x, y, w, h, *_, s in f]
pl = LicensePlateDetector(detection_model="yolo-v9-s-608-license-plate-end2end", providers=["CPUExecutionProvider"])
plate = lambda im: [(r.bounding_box.x1, r.bounding_box.y1, r.bounding_box.x2, r.bounding_box.y2, r.confidence) for r in pl.predict(im)]

def sheet(tag, fn, size=160, cols=10):
    tiles = []
    for im, n in zip(imgs, names):
        for (x1, y1, x2, y2, c) in fn(im):
            pw = int(0.3 * (x2 - x1)); ph = int(0.3 * (y2 - y1))
            crop = im[max(0, int(y1) - ph):int(y2) + ph, max(0, int(x1) - pw):int(x2) + pw]
            if crop.size == 0: continue
            t = cv2.resize(crop, (size, size)); cv2.putText(t, f"{c:.2f} {n[:5]}{n[-3:]}", (2, 12), 0, 0.4, (0, 255, 255), 1); cv2.putText(t, f"{int(x2-x1)}px", (2, size - 4), 0, 0.4, (0, 255, 0), 1)
            tiles.append(t)
    if not tiles: return
    while len(tiles) % cols: tiles.append(np.zeros_like(tiles[0]))
    rows = [np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)]
    cv2.imwrite(str(out / f"{tag}.jpg"), np.vstack(rows)); print(tag, len(tiles))

sheet("faces_y8l", y8("yolov8l-face")); sheet("faces_y8n", y8("yolov8n-face")); sheet("faces_yunet", yunet); sheet("plates_s608", plate)

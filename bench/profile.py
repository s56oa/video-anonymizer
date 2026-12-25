"""Time each pipeline stage in isolation. Usage: profile.py <frames_dir>"""
import glob, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import cv2, numpy as np
from video_anonymizer.detectors import FaceDetector, PlateDetector

imgs = [cv2.imread(f) for f in sorted(glob.glob(sys.argv[1] + "/front_*.jpg"))[:40]]
def t(label, fn, n=len(imgs)):
    fn(imgs[0]); t0 = time.perf_counter(); [fn(i) for i in imgs]; print(f"{label}: {1000*(time.perf_counter()-t0)/n:.1f} ms/call")
face = FaceDetector(Path("models/yolov8l-face-960x1280.onnx")); plate = PlateDetector()
t("face full call", face); t("plate full call", plate)
# face breakdown
x = np.zeros((1, 3, face.h, face.w), np.float32)
t("face session.run only", lambda i: face.sess.run(None, {face.name: x}))
def pre(i):
    s = min(face.w / i.shape[1], face.h / i.shape[0]); c = np.full((face.h, face.w, 3), 114, np.uint8)
    c[:round(i.shape[0]*s), :round(i.shape[1]*s)] = cv2.resize(i, (round(i.shape[1]*s), round(i.shape[0]*s)))
    return c[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255
t("face preprocess only", pre)
# parallel: 4 tiles x (face+plate)
pool = ThreadPoolExecutor(8)
def par(_):
    fs = [pool.submit(d, imgs[k]) for k in range(4) for d in (face, plate)]; [f.result() for f in fs]
t("4 tiles x face+plate parallel (per frame)", par, n=len(imgs))
def faces4(_): [f.result() for f in [pool.submit(face, imgs[k]) for k in range(4)]]
def plates4(_): [f.result() for f in [pool.submit(plate, imgs[k]) for k in range(4)]]
t("4 faces parallel", faces4); t("4 plates parallel", plates4)
big = cv2.imread(sorted(glob.glob(sys.argv[1] + "/front_*.jpg"))[0]); full = np.zeros((1920, 2560, 3), np.uint8)
raw = np.random.randint(0, 255, (1920, 2560, 3), np.uint8)
t("frame copy+tobytes (encode feed)", lambda i: raw.copy().tobytes())

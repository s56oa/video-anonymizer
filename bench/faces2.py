"""Benchmark ONNX face detectors (YOLOv8-face exports, SCRFD) via onnxruntime providers. Usage: faces2.py <frames_dir> <sheet_dir>"""
import glob, sys, time
from pathlib import Path
import cv2, numpy as np, onnxruntime as ort

files = sorted(glob.glob(str(Path(sys.argv[1]) / "*.jpg"))); imgs = [cv2.imread(f) for f in files]
names = [Path(f).stem for f in files]; out = Path(sys.argv[2]); out.mkdir(exist_ok=True)
PROV = {"cpu": ["CPUExecutionProvider"], "coreml": ["CoreMLExecutionProvider", "CPUExecutionProvider"]}

def letterbox(im, W, H):
    s = min(W / im.shape[1], H / im.shape[0]); nw, nh = round(im.shape[1] * s), round(im.shape[0] * s)
    canvas = np.full((H, W, 3), 114, np.uint8); canvas[:nh, :nw] = cv2.resize(im, (nw, nh)); return canvas, s

def nms(boxes, scores, thr):
    if not len(boxes): return []
    xywh = [[b[0], b[1], b[2] - b[0], b[3] - b[1]] for b in boxes]
    return list(np.array(cv2.dnn.NMSBoxes(xywh, [float(s) for s in scores], thr, 0.45)).flatten())

def yolo_runner(path, prov, size=1280, conf=0.25):
    sess = ort.InferenceSession(path, providers=PROV[prov]); inp = sess.get_inputs()[0].name
    def run(im):
        lb, s = letterbox(im, size, size)
        x = lb[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255
        o = sess.run(None, {inp: x})[0][0].T  # N x (4+nc)
        m = o[:, 4] > conf; o = o[m]
        b = np.stack([o[:, 0] - o[:, 2] / 2, o[:, 1] - o[:, 3] / 2, o[:, 0] + o[:, 2] / 2, o[:, 1] + o[:, 3] / 2], 1) / s
        keep = nms(b, o[:, 4], conf); return [(*b[i], o[i, 4]) for i in keep]
    return run

def scrfd_runner(path, prov, W=1280, H=960, conf=0.3):
    sess = ort.InferenceSession(path, providers=PROV[prov]); inp = sess.get_inputs()[0].name
    nout = len(sess.get_outputs()); fmc = 3; na = 2
    def run(im):
        lb, s = letterbox(im, W, H)
        blob = cv2.dnn.blobFromImage(lb, 1 / 128, (W, H), (127.5, 127.5, 127.5), swapRB=True)
        outs = sess.run(None, {inp: blob}); B, S_ = [], []
        for i, stride in enumerate((8, 16, 32)):
            sc, bb = outs[i][:, 0], outs[i + fmc] * stride
            h, w = H // stride, W // stride
            g = np.stack(np.mgrid[:h, :w][::-1], -1).astype(np.float32).reshape(-1, 2) * stride
            g = np.repeat(g, na, axis=0)
            m = sc > conf
            box = np.stack([g[:, 0] - bb[:, 0], g[:, 1] - bb[:, 1], g[:, 0] + bb[:, 2], g[:, 1] + bb[:, 3]], 1)
            B.append(box[m] / s); S_.append(sc[m])
        B = np.concatenate(B); S_ = np.concatenate(S_); keep = nms(B, S_, 0.4)
        return [(*B[i], S_[i]) for i in keep]
    return run

models = {}
for p in ["cpu", "coreml"]:
    models[f"y8n-face onnx {p}"] = yolo_runner("models/yolov8n-face.onnx", p)
    models[f"y8l-face onnx {p}"] = yolo_runner("models/yolov8l-face.onnx", p)
    models[f"scrfd_500m@1280 {p}"] = scrfd_runner("models/scrfd_500m.onnx", p)
    models[f"scrfd_10g@1280 {p}"] = scrfd_runner("models/scrfd_10g.onnx", p)

def sheet(tag, dets, size=160, cols=10):
    tiles = []
    for im, n, d in zip(imgs, names, dets):
        for x1, y1, x2, y2, c in d:
            pw, ph = int(0.3 * (x2 - x1)), int(0.3 * (y2 - y1))
            crop = im[max(0, int(y1) - ph):int(y2) + ph, max(0, int(x1) - pw):int(x2) + pw]
            if crop.size == 0: continue
            t = cv2.resize(crop, (size, size)); cv2.putText(t, f"{c:.2f} {n[:5]}{n[-3:]}", (2, 12), 0, 0.4, (0, 255, 255), 1); cv2.putText(t, f"{int(x2-x1)}px", (2, size - 4), 0, 0.4, (0, 255, 0), 1); tiles.append(t)
    if not tiles: return
    while len(tiles) % cols: tiles.append(np.zeros_like(tiles[0]))
    cv2.imwrite(str(out / f"{tag}.jpg"), np.vstack([np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)]))

for name, run in models.items():
    try:
        run(imgs[0]); run(imgs[0]); t0 = time.perf_counter(); dets = [run(im) for im in imgs]; dt = time.perf_counter() - t0
    except Exception as e:
        print("FAIL", name, repr(e)[:200]); continue
    pc = {c: sum(len(d) for d, f in zip(dets, names) if f.startswith(c)) for c in ("front", "rear", "left", "right")}
    print(f"{name}: {1000*dt/len(imgs):.1f} ms/frame, {sum(map(len, dets))} dets, {pc}", flush=True)
    if "coreml" not in name: sheet(name.replace(" ", "_").replace("@", "_"), dets)

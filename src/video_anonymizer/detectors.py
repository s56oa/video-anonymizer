"""Face (YOLOv8-face ONNX) and plate (open-image-models YOLOv9) detectors on onnxruntime's CoreML EP.

Both return boxes as (x1, y1, x2, y2, confidence) in the coordinates of the image they were given.
"""
import logging
import threading
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

NATIVE_CONF_OFFSET = 0.03  # see FaceDetector

PROVIDERS = {
    "coreml": ["CoreMLExecutionProvider", "CPUExecutionProvider"],
    "cpu": ["CPUExecutionProvider"],
}


def effective_face_conf(conf: float, backend: str) -> float:
    """Threshold actually applied by FaceDetector (the fp16 native model gets a small offset)."""
    return conf - NATIVE_CONF_OFFSET if backend == "native" else conf


class FaceDetector:
    """YOLOv8-face. `backend="native"` runs an fp16 .mlpackage on the Neural Engine via coremltools (fastest);
    "coreml"/"cpu" run the ONNX export on onnxruntime."""

    def __init__(self, model: Path, backend: str = "native", conf: float = 0.25, nms_iou: float = 0.45):
        self.nms_iou = nms_iou
        # One model instance is shared by the worker threads. coremltools does not document predict() as thread-safe
        # and the accelerator serializes calls anyway (measured), so serializing costs nothing.
        self._lock = threading.Lock()
        self.native = backend == "native"
        # fp16 on the Neural Engine scores slightly lower than the fp32 ONNX model; on the sample footage this
        # offset recovers every detection the ONNX model finds at `conf`.
        self.conf = effective_face_conf(conf, backend)
        if self.native:
            import coremltools as ct

            self.ml = ct.models.MLModel(str(model), compute_units=ct.ComputeUnit.CPU_AND_NE)
            shape = self.ml.get_spec().description.input[0].type.imageType
            self.h, self.w = shape.height, shape.width
            self.in_name = self.ml.get_spec().description.input[0].name
        else:
            self.sess = ort.InferenceSession(str(model), providers=PROVIDERS[backend])
            inp = self.sess.get_inputs()[0]
            self.in_name = inp.name
            self.h, self.w = inp.shape[2], inp.shape[3]

    def _raw(self, canvas: np.ndarray) -> np.ndarray:
        with self._lock:
            return self._infer(canvas)

    def _infer(self, canvas: np.ndarray) -> np.ndarray:
        if self.native:
            from PIL import Image

            out = next(iter(self.ml.predict({self.in_name: Image.fromarray(canvas[:, :, ::-1])}).values()))
            return out[0].T
        x = canvas[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255
        return self.sess.run(None, {self.in_name: x})[0][0].T

    def __call__(self, img: np.ndarray) -> list[tuple]:
        s = min(self.w / img.shape[1], self.h / img.shape[0])
        nw, nh = round(img.shape[1] * s), round(img.shape[0] * s)
        if (nw, nh) == (self.w, self.h):
            canvas = img
        else:
            canvas = np.full((self.h, self.w, 3), 114, np.uint8)
            canvas[:nh, :nw] = cv2.resize(img, (nw, nh))
        out = self._raw(canvas)
        out = out[out[:, 4] > self.conf]
        if not len(out):
            return []
        boxes = np.stack([out[:, 0] - out[:, 2] / 2, out[:, 1] - out[:, 3] / 2, out[:, 2], out[:, 3]], 1) / s
        keep = np.array(cv2.dnn.NMSBoxes(boxes.tolist(), out[:, 4].tolist(), self.conf, self.nms_iou)).flatten()
        return [(b[0], b[1], b[0] + b[2], b[1] + b[3], float(out[i, 4])) for i in keep for b in [boxes[i]]]


class _CheckedSession:
    """The library turns *every* inference error into "no plates". On CoreML one error is expected (a tile without any
    detection), all others must not pass as an empty result: that would publish readable plates."""

    BENIGN = "zero elements"

    def __init__(self, session):
        self.session = session
        self.failed = threading.local()  # one instance serves several worker threads

    def run(self, *args, **kwargs):
        self.failed.error = None
        try:
            return self.session.run(*args, **kwargs)
        except Exception as e:
            if self.BENIGN not in str(e):
                self.failed.error = e
            raise

    def check(self) -> None:
        error = getattr(self.failed, "error", None)
        if error is not None:
            raise RuntimeError(f"plate detector failed: {error}") from error


class PlateDetector:
    MODEL = "yolo-v9-s-608-license-plate-end2end"

    def __init__(self, backend: str = "coreml", conf: float = 0.25):
        from open_image_models import LicensePlateDetector

        # On CoreML the library logs an (harmless) error for every frame without any detection.
        ort.set_default_logger_severity(4)
        self.det = LicensePlateDetector(detection_model=self.MODEL, conf_thresh=conf, providers=PROVIDERS[backend])
        self.det.model = _CheckedSession(self.det.model)
        for name in list(logging.root.manager.loggerDict):  # the library configures its loggers on construction
            if name.startswith("open_image_models"):
                logging.getLogger(name).setLevel(logging.CRITICAL)

    def __call__(self, img: np.ndarray) -> list[tuple]:
        found = self.det.predict(img)
        self.det.model.check()
        return [(r.bounding_box.x1, r.bounding_box.y1, r.bounding_box.x2, r.bounding_box.y2, r.confidence)
                for r in found]

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from video_anonymizer.detectors import FaceDetector


class FakeSession:
    """Stands in for the model; records how many calls overlap."""

    def __init__(self):
        self.active = 0
        self.max_active = 0
        self.guard = threading.Lock()

    def run(self, *_):
        with self.guard:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        time.sleep(0.02)
        with self.guard:
            self.active -= 1
        return [np.zeros((1, 5, 4), np.float32)]


def make(fake):
    d = object.__new__(FaceDetector)
    d.nms_iou, d.conf, d.native = 0.45, 0.25, False
    d.sess, d.in_name, d.h, d.w = fake, "x", 64, 64
    d._lock = threading.Lock()
    return d


def test_model_calls_are_serialized_across_threads():
    fake = FakeSession()
    det = make(fake)
    img = np.zeros((64, 64, 3), np.uint8)
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda _: det(img), range(12)))
    assert fake.max_active == 1


def test_real_constructor_creates_the_lock():
    assert "_lock" in FaceDetector.__init__.__code__.co_names

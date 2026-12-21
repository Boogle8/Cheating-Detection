"""Linux CPU inference for YOLO11n person/phone detections."""

import time
import cv2
import numpy as np
import onnxruntime as ort


class Detector:
    def __init__(self):
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.net = ort.InferenceSession(
            ".private/fast.onnx", options, providers=["CPUExecutionProvider"]
        )
        self.width = 320
        self.costs = []

    def detect(self, frame):
        start = time.monotonic()
        h, w = frame.shape[:2]
        scale = self.width / max(w, h)
        a, b = round(w * scale), round(h * scale)
        x, y = (-a) % 32, (-b) % 32
        resized = cv2.resize(frame, (a, b))
        padded = cv2.copyMakeBorder(
            resized,
            y // 2,
            y - y // 2,
            x // 2,
            x - x // 2,
            cv2.BORDER_CONSTANT,
            value=(114, 114, 114),
        )
        blob = cv2.dnn.blobFromImage(padded, 1 / 255, swapRB=True)
        rows = self.net.run(None, {"image": blob})[0][0]
        boxes = []
        for col, kind, threshold in [(4, 0, 0.30), (5, 67, 0.45)]:
            candidates = rows[rows[:, col] >= threshold]
            if not len(candidates):
                continue
            rect = candidates[:, :4].copy()
            rect[:, :2] -= rect[:, 2:] / 2
            rect[:, :2] -= [x // 2, y // 2]
            rect /= scale
            for i in cv2.dnn.NMSBoxes(
                rect.tolist(), candidates[:, col].tolist(), threshold, 0.55
            ):
                left, top, bw, bh = map(float, rect[i])
                boxes.append(
                    [
                        max(0, left),
                        max(0, top),
                        min(w, left + bw),
                        min(h, top + bh),
                        float(candidates[i, col]),
                        kind,
                    ]
                )
        self.costs.append(time.monotonic() - start)
        if len(self.costs) >= 24:
            cost = np.median(self.costs)
            if cost > (0.030 if self.width <= 256 else 0.021):
                self.width = max(192, self.width - 64)
            elif cost < 0.013:
                self.width = min(512, self.width + 64)
            self.costs.clear()
        return boxes

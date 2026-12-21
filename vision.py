"""Shared CPU model, per-camera tracker and short volatile replay buffers."""

import os
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median

if sys.platform.startswith("linux"):
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    os.environ.setdefault("OMP_WAIT_POLICY", "PASSIVE")
import cv2
import numpy as np

os.environ.setdefault("YOLO_CONFIG_DIR", str(Path(".private").resolve()))
os.environ["YOLO_AUTOINSTALL"] = "false"
from ultralytics import YOLO
import head_motion

linux = sys.platform.startswith("linux")
stride = 1 if linux else 30
fast = None
detail_lock = threading.Lock()
face_lock = threading.Lock()
workers = ThreadPoolExecutor(max_workers=2)
lock = threading.RLock()
inference = threading.Lock()
model = None
phone_model = None
behavior = None
head_detector = None
events = []
cameras = {}
seats = "АБВГДЕ"
names = [f"{letter}{n}" for n in range(1, 5) for letter in seats]


def load():
    global model, behavior, phone_model, head_detector, fast
    with inference:
        if model is None:
            if linux and Path(".private/fast.onnx").is_file():
                import torch
                from realtime import Detector

                torch.set_num_threads(1)
                cv2.setNumThreads(1)
                fast = Detector()
            model = YOLO("yolo11n-seg.pt") if fast is None else fast
            phone_weights = Path(".private/yolo11s.pt")
            if phone_weights.is_file():
                phone_model = YOLO(phone_weights)
            if Path(".private/yunet.onnx").is_file():
                head_detector = cv2.FaceDetectorYN.create(
                    ".private/yunet.onnx", "", (320, 320), 0.85
                )
            if Path("behavior.pt").exists():
                behavior = YOLO("behavior.pt")
            if fast is None:
                model.predict(
                    np.zeros((384, 640, 3), np.uint8), verbose=False, device="cpu"
                )


def jpeg(frame):
    h, w = frame.shape[:2]
    if w > 960:
        frame = cv2.resize(frame, (960, round(h * 960 / w)))
    return cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes()


def signal(camera, seat, kind, score, stamp, demo=False):
    import secrets

    now = time.time()
    with lock:
        if not demo and (camera not in cameras or cameras[camera].stop.is_set()):
            return
        for e in events:
            if (
                (e["seat"], e["kind"], e["demo"]) == (seat, kind, demo)
                and now - e["last"] < 4
                and (seat != "Без места" or camera in e["sources"])
            ):
                e["last"] = now
                if score is not None:
                    e["score"] = max(e["score"], score)
                if camera not in e["sources"]:
                    e["sources"].append(camera)
                return
        events.insert(
            0,
            dict(
                id=secrets.token_hex(8),
                seat=seat,
                kind=kind,
                score=score,
                time=now,
                last=now,
                delay=round((now - stamp) * 1000),
                sources=[camera],
                demo=demo,
                review="",
                frames=[] if demo else list(cameras[camera].buffer),
            ),
        )
        del events[60:]


def overlap(first, second):
    left, top, right, bottom = first[:4]
    x1, y1, x2, y2 = second[:4]
    area = max(0, min(right, x2) - max(left, x1)) * max(
        0, min(bottom, y2) - max(top, y1)
    )
    union = (right - left) * (bottom - top) + (x2 - x1) * (y2 - y1) - area
    return area / union if union else 0


def phone_boxes(primary, secondary):
    candidates = [box for box in primary if box[5] == 67 and box[4] >= 0.45]
    candidates.extend(box for box in secondary if box[5] == 67 and box[4] >= 0.40)
    selected = []
    for box in sorted(candidates, key=lambda b: b[4], reverse=True):
        if not any(overlap(box, other) >= 0.35 for other in selected):
            selected.append(box)
    return selected


class Camera:
    def __init__(self, key, source, upload=None):
        self.key, self.source, self.upload = key, source, upload
        self.stop = threading.Event()
        self.analysis_lock = threading.Lock()
        self.buffer = deque(maxlen=26)
        self.preview = None
        self.zones = {}
        self.tracks = {}
        self.motion = {}
        self.serial = 0
        self.stats = dict(
            id=key, state="Подключение", count=0, ms=0, people=0, frame=0, updated=0
        )
        self.times = deque(maxlen=31)
        self.last_detail = self.last_head = self.last_preview = self.last_replay = 0
        self.extra = (0, [])
        self.face_task = None
        self.poses = {}
        self.history = deque(maxlen=30)

    def locate(self, x, y):
        zones = self.zones
        if not zones:
            return "Без места"
        seat = min(zones, key=lambda k: (zones[k][0] - x) ** 2 + (zones[k][1] - y) ** 2)
        a, b = zones[seat]
        return seat if (a - x) ** 2 + (b - y) ** 2 < 0.15**2 else "Без места"

    def face_scan(self, frame, people):
        try:
            return head_motion.observations(head_detector, frame, people)
        finally:
            face_lock.release()

    def detailed_scan(self, frame, stamp):
        try:
            result = phone_model.predict(
                frame, classes=[67], conf=0.40, imgsz=960, device="cpu", verbose=False
            )[0]
            self.extra = (time.monotonic(), result.boxes.data.tolist())
            for l, t, r, b, score, _ in self.extra[1]:
                h, w = frame.shape[:2]
                signal(
                    self.key,
                    self.locate((l + r) / (2 * w), (t + b) / (2 * h)),
                    "Телефон в кадре",
                    round(score * 100),
                    stamp,
                )
        finally:
            detail_lock.release()

    def analyze(self, frame, stamp):
        now = time.monotonic()
        if linux and len(self.times) >= 30 and now - self.times[-30] < 1:
            if self.stop.wait(1 - (now - self.times[-30])):
                return
        now = time.monotonic()
        with inference:
            if fast is not None:
                primary = fast.detect(frame)
            else:
                result = model.predict(
                    frame,
                    classes=[0, 67],
                    conf=0.30,
                    imgsz=640,
                    device="cpu",
                    verbose=False,
                )[0]
                primary = result.boxes.data.tolist()
        h, w = frame.shape[:2]
        self.tracks = {i: p for i, p in self.tracks.items() if stamp - p[2] < 3.5}
        available = set(self.tracks)
        people = []
        secondary = []
        if fast is not None and phone_model is not None:
            if now - self.last_detail >= 0.8 and detail_lock.acquire(False):
                self.last_detail = now
                workers.submit(self.detailed_scan, frame, stamp)
        elif phone_model is not None:
            with inference:
                details = phone_model.predict(
                    frame,
                    classes=[67],
                    conf=0.40,
                    imgsz=960,
                    device="cpu",
                    verbose=False,
                )[0]
            secondary = details.boxes.data.tolist()
        phones = phone_boxes(primary, secondary)
        for x1, y1, x2, y2, conf, cls in primary:
            x, y = (x1 + x2) / (2 * w), (y1 + y2) / (2 * h)
            if cls == 67:
                continue

            def distance(i):
                a, b, _ = self.tracks[i]
                return (x - a) ** 2 + (y - b) ** 2

            i = min(available, key=distance, default=None)
            if i is None or distance(i) > 0.12**2:
                self.serial += 1
                i = self.serial
            else:
                available.remove(i)
            self.tracks[i] = (x, y, stamp)
            people.append((i, x, y, list(map(int, (x1, y1, x2, y2)))))
        for left, top, right, bottom, score, _ in phones:
            seat = self.locate((left + right) / (2 * w), (top + bottom) / (2 * h))
            signal(self.key, seat, "Телефон в кадре", round(score * 100), stamp)
        poses = {}
        if fast is not None:
            if self.face_task is not None and self.face_task.done():
                poses = self.face_task.result()
                self.face_task = None
                self.poses = poses
            if not people:
                self.poses = {}
            elif (
                head_detector is not None
                and self.face_task is None
                and now - self.last_head >= 0.18
                and face_lock.acquire(False)
            ):
                self.last_head = now
                self.face_task = workers.submit(self.face_scan, frame, people)
        elif head_detector is not None and people:
            with inference:
                poses = head_motion.observations(head_detector, frame, people)
            self.poses = poses
        self.motion = {i: m for i, m in self.motion.items() if i in self.tracks}
        for i, x, y, _ in people:
            seat = self.locate(x, y)
            motion = self.motion.setdefault(i, head_motion.Motion())
            reason = motion.update(stamp, seat, poses.get(i))
            if reason:
                signal(self.key, seat, reason, None, stamp)
        if behavior and people:
            crops = [frame[a[1] : a[3], a[0] : a[2]] for _, _, _, a in people]
            with inference:
                predictions = behavior.predict(crops, device="cpu", verbose=False)
            for (_, x, y, _), p in zip(people, predictions):
                label = p.names[p.probs.top1]
                if label in ("note", "turn") and float(p.probs.top1conf) > 0.8:
                    signal(
                        self.key,
                        self.locate(x, y),
                        dict(note="Возможная шпаргалка", turn="Поворот в сторону")[
                            label
                        ],
                        round(float(p.probs.top1conf) * 100),
                        stamp,
                    )
        self.times.append(time.monotonic())
        if fast is not None and now - self.extra[0] < 0.5:
            phones = phone_boxes(phones, self.extra[1])
        if not linux or now - self.last_preview >= 0.12:
            self.last_preview = now
            annotated = (
                frame.copy()
                if fast is not None
                else result[result.boxes.cls == 0].plot(labels=True)
            )
            if fast is not None:
                for _, _, _, (l, t, r, b) in people:
                    cv2.rectangle(annotated, (l, t), (r, b), (30, 255, 190), 2)
            for left, top, right, bottom, score, _ in phones:
                cv2.rectangle(
                    annotated,
                    (int(left), int(top)),
                    (int(right), int(bottom)),
                    (0, 165, 255),
                    3,
                )
                cv2.putText(
                    annotated,
                    f"Phone {score:.0%}",
                    (int(left), max(int(top) - 7, 20)),
                    0,
                    0.65,
                    (0, 165, 255),
                    2,
                )
            for i, x, y, (l, t, _, _) in people:
                cv2.putText(
                    annotated, f"#{i}", (l + 3, t + 26), 0, 0.7, (30, 255, 190), 2
                )
            self.preview = jpeg(annotated)
        self.history.append((time.time() - stamp) * 1000)
        self.stats.update(
            count=self.stats["count"] + 1,
            ms=round(median(self.history)),
            people=len(people),
            phones=len(phones),
            poses=sum(bool(p) for p in self.poses.values()),
            updated=time.time(),
        )

    def remember(self, data, stamp):
        if self.preview is None:
            self.preview = data
            self.stats.update(ready=True, updated=stamp)
        with lock:
            self.buffer.append(data)
            for e in events:
                if (
                    e["sources"][0] == self.key
                    and stamp - e["last"] <= 5
                    and len(e["frames"]) < 180
                ):
                    e["frames"].append(data)

    def open_device(self):
        from cv2_enumerate_cameras import enumerate_cameras

        options = [(self.source, cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_V4L2)]
        device_path = getattr(self, "path", "")
        if device_path and os.name == "nt":
            prefix = device_path.lower().split("#{")[0]
            for cam in enumerate_cameras(cv2.CAP_MSMF):
                if cam.path and cam.path.lower().split("#{")[0] == prefix:
                    options.append((cam.index, cv2.CAP_MSMF))
        for index, backend in options:
            if self.stop.is_set():
                break
            cap = cv2.VideoCapture(index, backend)
            if linux and cap.isOpened():
                cap.set(cv2.CAP_PROP_FPS, 30)
            if cap.isOpened():
                ok, first = cap.read()
                if ok:
                    return cap, first
            cap.release()
        return None, None

    def run(self):
        cap = None
        try:
            load()
            if self.stop.is_set():
                return
            first = None
            if isinstance(self.source, int):
                cap, first = self.open_device()
            else:
                cap = cv2.VideoCapture(self.source)
            if cap is None or not cap.isOpened():
                self.stats.update(state="Источник недоступен")
                return
            fps = cap.get(cv2.CAP_PROP_FPS)
            fps = fps if 1 <= fps <= 120 else 30
            self.stats.update(state="В эфире", fps=round(fps, 1))
            start = time.monotonic()
            n = 0
            last = 0
            while not self.stop.is_set():
                if first is not None:
                    ok, frame, first = True, first, None
                else:
                    ok, frame = cap.read()
                if not ok:
                    self.stats.update(
                        state="Запись завершена" if self.upload else "Нет сигнала"
                    )
                    break
                n += 1
                if self.upload:
                    self.stop.wait(max(0, start + n / fps - time.monotonic()))
                stamp = time.time()
                if stamp - last >= 0.19 or n == 1:
                    last = stamp
                    self.remember(jpeg(frame), stamp)
                if (
                    linux
                    and fps > 30
                    and int((n - 1) * 30 / fps) == int((n - 2) * 30 / fps)
                    and n > 1
                ):
                    continue
                if n % stride == 0:
                    self.stats.update(frame=n)
                    self.analyze(frame, stamp)
        except Exception:
            self.stats.update(state="Ошибка обработки")
            import traceback

            traceback.print_exc()
        finally:
            if cap is not None:
                cap.release()
            if self.upload:
                self.upload.unlink(missing_ok=True)
            self.buffer.clear()

"""Coarse head orientation from YuNet landmarks. No face identity or gaze inference."""

from collections import deque

import cv2
import numpy as np


def direction(points):
    eye1, eye2, nose, lip1, lip2 = points
    axis = eye2 - eye1
    width = np.linalg.norm(axis)
    if width < 15:
        return None
    eyes = (eye1 + eye2) / 2
    mouth = (lip1 + lip2) / 2
    vertical = np.array([-axis[1], axis[0]]) / width
    height = (mouth - eyes) @ vertical
    if height < 0.45 * width or height > 2 * width:
        return None
    yaw = (nose - eyes) @ axis / width**2
    pitch = (nose - eyes) @ vertical / height
    if abs(yaw) > 0.34:
        return "left" if yaw < 0 else "right"
    if abs(yaw) < 0.21:
        if 0.77 <= pitch <= 1.05:
            return "down"
        if 0.30 <= pitch <= 0.63:
            return "front"
    return None


def observations(detector, frame, people):
    h, w = frame.shape[:2]
    scale = min(1, 1280 / max(h, w))
    if scale < 1:
        frame = cv2.resize(frame, None, fx=scale, fy=scale)
    detector.setInputSize(frame.shape[1::-1])
    _, faces = detector.detect(frame)
    if faces is None:
        return {}
    found = {}
    for face in faces:
        pts = face[4:14].reshape(5, 2)
        x, y = pts[:2].mean(axis=0) / scale
        matches = [
            i
            for i, _, _, (l, t, r, b) in people
            if l <= x <= r and t <= y <= t + (b - t) * 0.55
        ]
        if len(matches) == 1:
            i = matches[0]
            found[i] = direction(pts) if i not in found else None
    return found


class Motion:
    def __init__(self):
        self.changes = deque(maxlen=5)
        self.last = self.alerted = float("-inf")
        self.seat = None

    def update(self, stamp, seat, pose):
        if seat != self.seat or stamp - self.last > 3.5:
            self.changes.clear()
        if not pose:
            return
        self.last, self.seat = stamp, seat
        if self.changes and self.changes[-1][1] == pose:
            self.changes[-1] = (stamp, pose)
            return
        self.changes.append((stamp, pose))
        if stamp - self.alerted < 20:
            return
        poses = [p for t, p in self.changes if stamp - t <= 15]
        if poses == ["down", "front", "down", "front", "down"]:
            reason = "Три наклона головы с поворотом лица к камере между ними"
        elif any(poses[-3:] == [side, "front", side] for side in ("left", "right")):
            reason = "Два поворота головы в одну сторону"
        else:
            return
        self.alerted = stamp
        self.changes.clear()
        return reason

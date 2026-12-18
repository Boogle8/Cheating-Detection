"""Exercise the actual CPU model on a simple synthetic fixture. No student data."""

import time

import numpy as np
from PIL import Image, ImageDraw

import vision as v

im = Image.new("RGB", (720, 540), "#b9acab")
d = ImageDraw.Draw(im)
d.rounded_rectangle(
    (261, 63, 460, 480), radius=26, fill="#383335", outline="#111015", width=6
)
d.rounded_rectangle((265, 65, 456, 477), radius=25, fill="#121215")
d.rounded_rectangle((272, 100, 450, 436), radius=2, fill="#557b97")
d.ellipse((345, 442, 375, 472), fill="#171617", outline="#797779", width=2)
d.rounded_rectangle((337, 80, 383, 85), radius=2, fill="#4d5053")
for i in range(4):
    for j in range(5):
        x, y = 282 + i * 42, 120 + j * 55
        d.rounded_rectangle(
            (x, y, x + 28, y + 28),
            radius=6,
            fill=["#f87150", "#5bc580", "#eee", "#697ed2", "#485870"][(i + j) % 5],
        )
        d.ellipse((x + 9, y + 9, x + 19, y + 19), fill="white")
b = Image.new("RGB", (720, 540), "#b9acab")
b.paste(im.resize((396, 297)), (161, 121))
v.load()
camera = v.Camera("one", 0)
v.cameras[camera.key] = camera
camera.zones = {"А1": (0.5, 0.5)}
for _ in range(2):
    camera.analyze(np.asarray(b)[:, :, ::-1].copy(), time.time())
assert len(v.events) == 1 and v.events[0]["seat"] == "А1", v.events
other = v.Camera("two", 1)
v.cameras[other.key] = other
v.signal("two", "А1", "Телефон в кадре", 60, time.time())
assert len(v.events) == 1 and len(v.events[0]["sources"]) == 2
print("OK")

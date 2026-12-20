import hashlib
import subprocess
import sys
import urllib.request
import webbrowser
from pathlib import Path

import psutil

root = Path(__file__).resolve().parent
pid = root / ".private/server.pid"
running = None
if pid.exists():
    try:
        process = psutil.Process(int(pid.read_text()))
        if (
            Path(process.cwd()) == root
            and "app.py" in process.cmdline()
            and process.name() == "python.exe"
        ):
            running = process
    except (psutil.Error, ValueError):
        pass
if "--stop" in sys.argv:
    if running:
        running.terminate()
        running.wait(timeout=10)
    sys.exit()
if running:
    webbrowser.open("http://127.0.0.1:8716")
    sys.exit()


def check_weights(model, expected, url=None):
    model.parent.mkdir(exist_ok=True)
    candidate = model if model.exists() else model.with_suffix(".part")
    if candidate != model:
        urllib.request.urlretrieve(
            url
            or "https://github.com/ultralytics/assets/releases/download/v8.3.0/"
            + model.name,
            candidate,
        )
    if hashlib.sha256(candidate.read_bytes()).hexdigest() != expected:
        sys.exit(f"Check {model.name}. SHA256 mismatch.")
    if candidate != model:
        candidate.replace(model)


check_weights(
    root / "yolo11n-seg.pt",
    "55ed65c56c91713d23e8402371c6c49a6fd84f257f7dce452e8d70e41dcbe152",
)
try:
    check_weights(
        root / ".private/yolo11s.pt",
        "85a76fe86dd8afe384648546b56a7a78580c7cb7b404fc595f97969322d502d5",
    )
except OSError:
    print("YOLO11s unavailable. Using YOLO11n-seg only.")

try:
    check_weights(
        root / ".private/yunet.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    )
except OSError:
    print("YuNet unavailable. Head movement analysis disabled.")

sys.exit(subprocess.call([sys.executable, "app.py", "--open"]))

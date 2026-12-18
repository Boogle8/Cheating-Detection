import hashlib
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
    if ("--lan" in sys.argv) != ("--lan" in running.cmdline()):
        print("Stop the previous session with Stop.cmd before switching modes.")
        sys.exit(1)
    webbrowser.open("http://127.0.0.1:8716")
    sys.exit()
model = root / "yolo11n-seg.pt"
if not model.exists():
    urllib.request.urlretrieve(
        "https://github.com/ultralytics/assets/releases/download/v8.3.0/" + model.name,
        model,
    )
if (
    hashlib.sha256(model.read_bytes()).hexdigest()
    != "55ed65c56c91713d23e8402371c6c49a6fd84f257f7dce452e8d70e41dcbe152"
):
    sys.exit("Check YOLO weights. SHA256 mismatch.")
import subprocess

sys.exit(subprocess.call([sys.executable, "app.py", "--open", *sys.argv[1:]]))

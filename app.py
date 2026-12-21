import hashlib
import os
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

desktop = os.getenv("VIZU_DESKTOP") == "1"
if desktop:
    import desktop_ai

    sys.stdout = sys.stderr = open(
        ".private/application.log", "w", encoding="utf8", buffering=1
    )

from cv2_enumerate_cameras import enumerate_cameras
from flask import Flask, Response, abort, redirect, request, send_file
from waitress import serve

import vision as v
from solutions import review

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 512 * 1024**2
private = Path(".private").resolve()
private.mkdir(exist_ok=True)
token = secrets.token_urlsafe(28)
local = "127.0.0.1:18716" if desktop else "127.0.0.1:8716"


def admin():
    return request.remote_addr == "127.0.0.1" and request.host == local


@app.before_request
def auth():
    if not admin():
        abort(403)
    if request.path in (
        "/manifest.webmanifest",
        "/sw.js",
        "/192.png",
        "/512.png",
        "/180.png",
    ):
        return send_file(
            request.path[1:],
            mimetype="application/manifest+json"
            if request.path.endswith("manifest")
            else None,
        )
    if request.method == "POST" and request.headers.get("Origin") != f"http://{local}":
        abort(403)
    if request.path == "/" and request.cookies.get("session") != token:
        response = redirect("/")
        response.set_cookie("session", token, httponly=True, samesite="Strict")
        return response
    if request.cookies.get("session") != token:
        abort(401)


@app.after_request
def protect(r):
    if desktop:
        r.headers["X-Vizu"] = "desktop"
    r.headers["Cache-Control"] = "no-store"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "same-origin"
    return r


@app.get("/")
def home():
    return send_file("index.html")


@app.get("/state")
def state():
    with v.lock:
        return dict(
            admin=admin(),
            remote=False,
            desktop=desktop,
            linux=desktop and os.name == "posix",
            stride=v.stride,
            model=v.model is not None,
            phone_detector=v.phone_model is not None,
            behavior_detector=v.behavior is not None,
            head_detector=v.head_detector is not None,
            cameras=[
                dict(
                    **c.stats,
                    analysis_fps=sum(time.monotonic() - t < 1 for t in c.times.copy()),
                    zones=c.zones,
                    stale=time.time() - c.stats["updated"] > 6,
                )
                for c in v.cameras.values()
            ],
            events=[
                dict(
                    **{k: a for k, a in e.items() if k != "frames"},
                    length=len(e["frames"]),
                )
                for e in v.events
            ],
        )


def devices():
    result = []
    for cam in enumerate_cameras(
        v.cv2.CAP_DSHOW if os.name == "nt" else v.cv2.CAP_V4L2
    ):
        name = cam.name or f"Камера {cam.index + 1}"
        if cam.vid is not None and cam.pid is not None:
            name += f" ({cam.vid:04x}:{cam.pid:04x})"
        uid = hashlib.sha256((cam.path or f"{cam.index}-{name}").encode()).hexdigest()[
            :20
        ]
        result.append(dict(id=uid, name=name, index=cam.index, path=cam.path))
    return result


@app.get("/devices")
def list_devices():
    if not admin():
        abort(403)
    return dict(devices=[dict(id=d["id"], name=d["name"]) for d in devices()])


@app.post("/camera")
def camera():
    f = request.files.get("video")
    if not f and not admin():
        abort(403)
    upload = None
    device = None
    if f:
        ext = Path(f.filename).suffix.lower()
        if ext not in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
            abort(400)
        upload = private / (secrets.token_hex(12) + ext)
        f.save(upload)
        src = str(upload)
    elif "device" in request.form:
        selected = request.form["device"]
        device = next(
            (item for item in devices() if selected in ("default", item["id"])), None
        )
        if not device:
            abort(409)
        src = device["index"]
    else:
        src = request.form["source"].strip()
        if src.isdigit() and len(src) < 3:
            src = int(src)
        elif not src.startswith(("rtsp://", "rtsps://")):
            abort(400)
    with v.lock:
        zones = {}
        if device:
            for existing in list(v.cameras.values()):
                if getattr(existing, "device_id", None) == device[
                    "id"
                ] and existing.stats["state"] in ("В эфире", "Подключение"):
                    return dict(id=existing.key)
                if getattr(existing, "device_id", None) == device["id"]:
                    zones = existing.zones
                    existing.stop.set()
                    v.cameras.pop(existing.key)
        key = secrets.token_hex(4)
        c = v.Camera(key, src, upload)
        if upload:
            c.stats.update(name=Path(f.filename).name[:100], recording=True)
        if device:
            c.device_id = device["id"]
            c.path = device["path"]
            c.zones = zones
            c.stats.update(name=device["name"], device=device["id"])
        v.cameras[key] = c
        threading.Thread(target=c.run, daemon=True).start()
    return dict(id=key)


@app.post("/browser-camera")
def browser_camera():
    with v.lock:
        key = secrets.token_hex(4)
        c = v.Camera(key, None)
        c.stats.update(
            name=str(request.json.get("name", "Камера браузера"))[:100], browser=True
        )
        v.cameras[key] = c
    return dict(id=key)


@app.post("/browser-frame/<key>/<int:n>")
def browser_frame(key, n):
    if not request.content_length or request.content_length > 3000000:
        abort(403)
    c = v.cameras.get(key)
    if not c or not c.stats.get("browser"):
        abort(404)
    stamp = time.time()
    data = request.get_data()
    frame = v.cv2.imdecode(v.np.frombuffer(data, v.np.uint8), v.cv2.IMREAD_COLOR)
    if frame is None:
        abort(400)
    if not v.linux or stamp - c.last_replay >= 0.19:
        c.last_replay = stamp
        c.remember(v.jpeg(frame), stamp)
    c.stats.update(state="В эфире", updated=stamp)
    if n % v.stride == 0:
        with c.analysis_lock:
            if not c.stop.is_set() and n > c.stats["frame"]:
                v.load()
                c.stats.update(frame=n)
                c.analyze(frame, stamp)
    return {}


@app.get("/frame/<key>")
def frame(key):
    c = v.cameras.get(key)
    if not c or not c.preview:
        abort(404)
    return Response(c.preview, mimetype="image/jpeg")


@app.get("/clip/<key>/<int:n>")
def clip(key, n):
    with v.lock:
        for e in v.events:
            if e["id"] == key and n < len(e["frames"]):
                return Response(e["frames"][n], mimetype="image/jpeg")
    abort(404)


@app.post("/action")
def action():
    d = request.json
    op = d["op"]
    with v.lock:
        if op == "review":
            for e in v.events:
                if e["id"] == d["id"] and d["value"] in ["Проверено", "Ложное", ""]:
                    e["review"] = d["value"]
            return {}
        if op == "demo":
            v.signal("demo", "В2", "Телефон в кадре", 92, time.time(), True)
        elif op == "clear":
            v.events.clear()
        elif op == "stop":
            c = v.cameras.pop(d["id"], None)
            if c:
                c.stop.set()
        elif op == "zones":
            v.cameras[d["id"]].zones = {
                k: [x, y]
                for k, (x, y) in d["zones"].items()
                if k in v.names and 0 <= x <= 1 and 0 <= y <= 1
            }
        else:
            abort(400)
    return {}


@app.post("/linux-exit")
def linux_exit():
    if not desktop or os.name != "posix":
        abort(404)

    def stop():
        with v.lock:
            for camera in v.cameras.values():
                camera.stop.set()
        if desktop_ai.server and desktop_ai.server.poll() is None:
            desktop_ai.server.terminate()
        os._exit(0)

    threading.Timer(0.35, stop).start()
    return {}


@app.route("/desktop-model", methods=["GET", "POST"])
def desktop_model():
    if not desktop:
        abort(404)
    if request.method == "POST" and request.json.get("choose"):
        return desktop_ai.choose()
    return desktop_ai.status(request.method == "POST")


@app.post("/solution")
def solution():
    if not request.content_length or request.content_length > 24 * 1024**2:
        abort(413)
    d = request.json if request.is_json else request.form
    if not hasattr(d, "get"):
        abort(400)
    tasks = request.files.getlist("taskPhoto")
    works = request.files.getlist("workPhoto")
    if len(tasks) > 5 or len(works) > 5:
        abort(413)
    fields = [d.get(k, "") for k in ("task", "reference", "work")]
    if (
        not all(isinstance(s, str) for s in fields)
        or sum(map(len, fields)) > 5000
        or not (fields[0].strip() or tasks)
        or not (fields[2].strip() or works)
    ):
        abort(400)
    return review(*fields, tasks, works)


voice_slot = threading.Lock()


@app.post("/voice")
def voice():
    if not request.content_length or request.content_length > 16000000:
        abort(413)
    with voice_slot:
        try:
            result = subprocess.run(
                [
                    sys.executable
                    if desktop
                    else "D:/AI/VoxCPM/.venv/Scripts/python.exe",
                    "speech.py",
                ],
                input=request.files["file"].read(),
                capture_output=True,
                timeout=120,
                env=dict(os.environ, HF_HUB_OFFLINE="1"),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired):
            abort(503)
    if result.returncode:
        abort(422)
    return dict(text=result.stdout.decode("utf8").strip())


@app.post("/ocr")
def ocr():
    if not request.content_length or request.content_length > 16000000:
        abort(413)
    path = private / (secrets.token_hex(12) + ".jpg")
    try:
        request.files["file"].save(path)
        p = subprocess.run(
            ["tesseract", str(path), "stdout", "-l", "rus+eng"]
            if os.name == "posix"
            else [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                Path("ocr.ps1").read_text(encoding="utf8"),
            ],
            env=dict(os.environ, OCR_FILE=str(path)),
            capture_output=True,
            timeout=35,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if p.returncode:
            abort(422)
        return dict(text=p.stdout.decode("utf8").strip())
    finally:
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    (private / "server.pid").write_text(str(os.getpid()))
    threading.Thread(target=v.load, daemon=True).start()
    if "--open" in sys.argv:
        threading.Timer(1, lambda: webbrowser.open("http://" + local)).start()
    print("http://" + local, flush=True)
    serve(app, listen=local, threads=10, url_scheme="http")

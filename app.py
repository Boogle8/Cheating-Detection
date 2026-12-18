import io
import hashlib
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import qrcode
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
pin = f"{secrets.randbelow(100000000):08d}"
attempts = []
public_host = os.environ.get("VIZHU_PUBLIC_HOST", "")
managed_tunnel = "--managed-tunnel" in sys.argv
remote_mode = managed_tunnel or bool(public_host)
port = 8717 if remote_mode else 8716
lan = "--lan" in sys.argv
local = f"127.0.0.1:{port}"
host = local
if lan:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 80))
        host = f"{s.getsockname()[0]}:{port}"


def admin():
    return (
        not remote_mode and request.remote_addr == "127.0.0.1" and request.host == local
    )


def public_session():
    if managed_tunnel:
        try:
            expected_host = (
                (private / "tunnel-host.txt").read_text(encoding="ascii").strip()
            )
        except OSError:
            return False
    else:
        expected_host = public_host
    return bool(expected_host and request.host == expected_host)


@app.before_request
def auth():
    if remote_mode and not public_session():
        abort(403)
    if not remote_mode and request.host not in (host, local):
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
    scheme = "https" if public_session() else "http"
    if (
        request.method == "POST"
        and request.headers.get("Origin") != f"{scheme}://{request.host}"
    ):
        abort(403)
    if (
        request.path == "/pair"
        and request.method == "POST"
        and (lan or public_session())
    ):
        with v.lock:
            attempts[:] = [t for t in attempts if time.monotonic() - t < 60]
            if len(attempts) >= 10:
                return "Слишком много попыток. Повторите через минуту.", 429
            attempts.append(time.monotonic())
            if not secrets.compare_digest(
                request.form.get("pin", "").encode(), pin.encode()
            ):
                return redirect("/?retry=1")
        r = redirect("/?camera=1" if public_session() else "/", code=303)
        r.set_cookie(
            "session",
            token,
            httponly=True,
            secure=public_session(),
            samesite="Lax",
            max_age=86400,
        )
        return r
    if (
        request.path == "/"
        and (
            admin()
            or (
                not remote_mode
                and secrets.compare_digest(
                    request.args.get("key", "").encode(), token.encode()
                )
            )
        )
        and (request.args or request.cookies.get("session") != token)
    ):
        r = redirect("/")
        r.set_cookie("session", token, httponly=True, samesite="Lax", max_age=86400)
        return r
    if request.cookies.get("session") != token:
        if request.path == "/" and (lan or public_session()):
            return send_file("pair.html")
        if request.path == "/state":
            abort(401)
        abort(403)


@app.after_request
def protect(r):
    r.headers["Cache-Control"] = "no-store"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "same-origin"
    return r


@app.get("/")
def home():
    return send_file("index.html")


@app.get("/qr")
def qr():
    if not admin() or not lan:
        abort(403)
    buf = io.BytesIO()
    qrcode.make(f"http://{host}/?key={token}").save(buf, format="PNG")
    return Response(buf.getvalue(), mimetype="image/png")


@app.get("/state")
def state():
    with v.lock:
        return dict(
            admin=admin(),
            remote=public_session(),
            pin=pin if admin() and lan else None,
            lan=lan,
            model=v.model is not None,
            cameras=[
                dict(
                    **c.stats, zones=c.zones, stale=time.time() - c.stats["updated"] > 6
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
    for cam in enumerate_cameras(v.cv2.CAP_DSHOW):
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
    if not (admin() or public_session()):
        abort(403)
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
    if not (admin() or public_session()):
        abort(403)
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
    if (
        not (admin() or public_session())
        or not request.content_length
        or request.content_length > 3000000
    ):
        abort(403)
    c = v.cameras.get(key)
    if not c or not c.stats.get("browser"):
        abort(404)
    stamp = time.time()
    data = request.get_data()
    frame = v.cv2.imdecode(v.np.frombuffer(data, v.np.uint8), v.cv2.IMREAD_COLOR)
    if frame is None:
        abort(400)
    c.remember(v.jpeg(frame), stamp)
    c.stats.update(state="В эфире", updated=stamp)
    if n % v.stride == 0:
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
        if not admin() and not (
            public_session() and op in ("demo", "clear", "stop", "zones")
        ):
            abort(403)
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


@app.post("/solution")
def solution():
    if not request.content_length or request.content_length > 40000:
        abort(413)
    d = request.json
    fields = [d.get(k, "") for k in ("task", "reference", "work")]
    if (
        not all(isinstance(s, str) for s in fields)
        or sum(map(len, fields)) > 5000
        or not fields[0].strip()
        or not fields[2].strip()
    ):
        abort(400)
    return review(*fields)


voice_slot = threading.Lock()


@app.post("/voice")
def voice():
    if not request.content_length or request.content_length > 16000000:
        abort(413)
    with voice_slot:
        try:
            result = subprocess.run(
                ["D:/AI/VoxCPM/.venv/Scripts/python.exe", "speech.py"],
                input=request.files["file"].read(),
                capture_output=True,
                timeout=120,
                env=dict(os.environ, HF_HUB_OFFLINE="1"),
                creationflags=subprocess.CREATE_NO_WINDOW,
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
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                Path("ocr.ps1").read_text(encoding="utf8"),
            ],
            env=dict(os.environ, OCR_FILE=str(path)),
            capture_output=True,
            timeout=35,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if p.returncode:
            abort(422)
        return dict(text=p.stdout.decode("utf8").strip())
    finally:
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    if managed_tunnel:
        (private / "remote-code.txt").write_text(pin + "\n", encoding="ascii")
    elif public_host:
        (private / "remote-session.txt").write_text(
            f"https://{public_host}\n{pin}\n", encoding="utf-8"
        )
    else:
        (private / "server.pid").write_text(str(os.getpid()))
    threading.Thread(target=v.load, daemon=True).start()
    if "--open" in sys.argv:
        threading.Timer(1, lambda: webbrowser.open("http://" + local)).start()
    print("http://" + local, flush=True)
    serve(app, listen=" ".join(set([host, local])), threads=10, url_scheme="http")

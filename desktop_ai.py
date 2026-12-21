"""Local desktop model manager."""

import hashlib
import os
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path
import requests

config = Path(".private/qwen-folder.txt")
folder = (
    Path(config.read_text(encoding="utf8").strip())
    if config.exists()
    else Path("Models").resolve()
)
base = "https://huggingface.co/huihui-ai/Huihui-Qwen4-35B-A3B-abliterated-GGUF/resolve/main/unsloth/"
files = [
    (
        "UD-IQ2_XS/Qwen4-35B-A3B-UD-IQ2_XS-00001-of-00002.gguf",
        12954108000,
        "5b0313228c215974ff073fb4d8810daa4ac078c168aded2006a176749570d70f",
    ),
    (
        "UD-IQ2_XS/Qwen4-35B-A3B-UD-IQ2_XS-00002-of-00002.gguf",
        11520258240,
        "419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4",
    ),
    (
        "mmproj-BF16.gguf",
        902822144,
        "db3ccef727493272bd338ca87a3e186caaf5fe442118de1c561f7e07ac15a70e",
    ),
]
total = sum(n for _, n, _ in files)
key = secrets.token_hex(32)
headers = {"Authorization": "Bearer " + key}
url = "http://127.0.0.1:19931"
lock = threading.Lock()
state = {"phase": "idle", "message": ""}
server = None


def size(path):
    try:
        return path.stat().st_size
    except OSError:
        return 0


def storage():
    remaining = 0
    for name, length, _ in files:
        dest = folder / name
        if size(dest) != length:
            part = size(dest.with_suffix(".part"))
            remaining += length - (part if part <= length else 0)
    parent = folder
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent
    try:
        free = shutil.disk_usage(parent).free
    except OSError:
        free = None
    return dict(folder=str(folder), remaining=remaining, free=free)


def choose():
    global folder
    if state["phase"] in ("loading", "ready"):
        return dict(
            error="Для смены папки завершите работу приложения и откройте его заново."
        )
    try:
        if os.name == "posix":
            if shutil.which("zenity"):
                dialog = [
                    "zenity",
                    "--file-selection",
                    "--directory",
                    "--title=Выберите папку для Qwen",
                ]
            elif shutil.which("kdialog"):
                dialog = ["kdialog", "--getexistingdirectory", str(Path.home())]
            else:
                return dict(
                    error="Для выбора папки установите zenity или kdialog. Также можно задать путь в файле .private/qwen-folder.txt."
                )
            env = os.environ.copy()
            for var in ["LD_LIBRARY_PATH", "PYTHONHOME", "TESSDATA_PREFIX"]:
                env.pop(var, None)
            raw = subprocess.run(
                dialog, capture_output=True, encoding="utf8", env=env
            ).stdout.rstrip("\n")
        else:
            raw = subprocess.check_output(
                [str(Path("VizuClass.exe").resolve()), "--folder"],
                encoding="utf8",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        if not raw:
            return storage()
        target = Path(raw)
        if not target.is_absolute() or target.drive.startswith("\\"):
            return dict(error="Выберите папку на локальном диске.")
        if (
            target.name.lower() != "vizuclass-models"
            and not any((target / name).exists() for name, _, _ in files)
            and target != Path("Models").resolve()
        ):
            target = target / "VizuClass-Models"
        with lock:
            if state["phase"] in ("loading", "ready"):
                return dict(error="Qwen уже запускается. Смена папки отменена.")
            target.mkdir(parents=True, exist_ok=True)
            import tempfile

            with tempfile.TemporaryFile(dir=target):
                pass
            temp = config.with_suffix(".tmp")
            temp.write_text(str(target), encoding="utf8")
            temp.replace(config)
            folder = target
            update("idle", "")
            return storage()
    except (OSError, subprocess.SubprocessError):
        return dict(error="Не удалось выбрать папку. Проверьте доступ для записи.")


def update(phase, message):
    global state
    state = dict(phase=phase, message=message)


def fetch():
    folder.mkdir(exist_ok=True)
    done = 0
    for name, length, expected in files:
        dest = folder / name
        dest.parent.mkdir(exist_ok=True)
        if size(dest) == length:
            done += length
            continue
        part = dest.with_suffix(".part")
        offset = size(part)
        if offset > length:
            part.unlink()
            offset = 0
        space = storage()
        if space["free"] is None or space["free"] < space["remaining"]:
            update(
                "error",
                f"В папке {folder} доступно {(space['free'] or 0) / 1e9:.2f} ГБ. Нужно ещё {space['remaining'] / 1e9:.2f} ГБ. Выберите другую папку Qwen.",
            )
            return False
        if offset < length:
            with requests.get(
                base + name,
                headers={"Range": f"bytes={offset}-"},
                stream=True,
                timeout=(15, 90),
            ) as r:
                r.raise_for_status()
                if r.status_code == 200:
                    offset = 0
                elif not r.headers.get("Content-Range", "").startswith(
                    f"bytes {offset}-"
                ):
                    raise ValueError
                with part.open("ab" if offset else "wb") as out:
                    for chunk in r.iter_content(1024**2):
                        if out.tell() + len(chunk) > length:
                            raise ValueError
                        out.write(chunk)
                        update(
                            "loading",
                            f"Загрузка Qwen · {(done + out.tell()) / 1e9:.2f} из {total / 1e9:.2f} ГБ",
                        )
        if size(part) != length:
            raise ValueError
        update("loading", "Проверяем целостность файлов Qwen…")
        with part.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                f.close()
                part.unlink()
                raise ValueError
        part.replace(dest)
        done += length
    return True


def start():
    global server
    try:
        if not fetch():
            return
    except (OSError, ValueError, requests.RequestException) as exc:
        update(
            "error",
            "Нет места в выбранной папке. Выберите другой диск."
            if getattr(exc, "errno", None) == 28
            else "Не удаётся записать файлы. Выберите другую папку Qwen."
            if isinstance(exc, PermissionError)
            else "Загрузка Qwen прервалась. Проверьте интернет и повторите проверку для продолжения.",
        )
        return
    update("loading", "Запуск Qwen с поддержкой фотографий…")
    try:
        with open(".private/qwen.log", "w") as log:
            server = subprocess.Popen(
                [
                    "llama/llama-server.exe"
                    if os.name == "nt"
                    else "llama/llama-server",
                    "--model",
                    str(folder / files[0][0]),
                    "--mmproj",
                    str(folder / files[2][0]),
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "19931",
                    "--api-key",
                    key,
                    "--alias",
                    "qwen4-local",
                    "--ctx-size",
                    "32768",
                    "--parallel",
                    "1",
                    "--fit",
                    "on",
                    "--load-mode",
                    "mmap",
                    "--lazy-mode",
                    "on",
                    "--no-webui",
                ],
                stdout=log,
                stderr=log,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        with requests.Session() as s:
            s.trust_env = False
            for _ in range(300):
                if server.poll() is not None:
                    break
                time.sleep(1)
                try:
                    r = s.get(
                        url + "/props",
                        headers=headers,
                        timeout=3,
                        allow_redirects=False,
                    )
                    if r.ok and r.json()["modalities"]["vision"]:
                        update("ready", "")
                        return
                except (requests.RequestException, ValueError, KeyError):
                    pass
        if server.poll() is None:
            server.terminate()
    except OSError:
        pass
    update(
        "error",
        "Запуск Qwen не удался. Проверьте свободную память и драйвер видеокарты. Подробности в .private/qwen.log.",
    )


def status(begin=False):
    with lock:
        if state["phase"] == "ready" and server.poll() is not None:
            update("idle", "")
        if begin and state["phase"] in ("idle", "error"):
            update("loading", "Подготовка Qwen…")
            threading.Thread(target=start, daemon=True).start()
        return dict(
            **state,
            **storage(),
            missing=any(size(folder / name) != n for name, n, _ in files),
        )

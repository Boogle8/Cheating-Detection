"""Local desktop model manager."""

import hashlib
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path
import requests

folder = Path("Models")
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
    return path.stat().st_size if path.exists() else 0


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
        if shutil.disk_usage(folder).free < total - done - offset + 500_000_000:
            update(
                "error",
                "Недостаточно места на диске. Освободите место для Qwen и повторите проверку.",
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
    except (OSError, ValueError, requests.RequestException):
        update(
            "error",
            "Загрузка Qwen прервалась. Проверьте интернет и повторите проверку для продолжения.",
        )
        return
    update("loading", "Запуск Qwen с поддержкой фотографий…")
    try:
        with open(".private/qwen.log", "w") as log:
            server = subprocess.Popen(
                [
                    "llama/llama-server.exe",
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
                creationflags=subprocess.CREATE_NO_WINDOW,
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
            **state, missing=any(size(folder / name) != n for name, n, _ in files)
        )

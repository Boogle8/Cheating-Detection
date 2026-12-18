"""Keep the Vercel entry point in sync with the Windows HTTPS tunnel."""

import argparse
import json
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path

import psutil
import requests

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / ".private"
DEPLOY = PRIVATE / "vizhu-klass"
HOST_FILE = PRIVATE / "tunnel-host.txt"
VERCEL_CONFIG = DEPLOY / "vercel.json"
PUBLISHED_HOST = PRIVATE / "published-tunnel-host.txt"
TUNNEL_URL = re.compile(r"https://([a-z0-9]+\.app\.lhr\.life)\b")


def newest_host(log):
    matches = TUNNEL_URL.findall(log.read_text(encoding="utf-8", errors="replace"))
    return matches[-1] if matches else ""


def configure_host(host):
    temporary = HOST_FILE.with_suffix(".tmp")
    temporary.write_text(host + "\n", encoding="ascii")
    temporary.replace(HOST_FILE)


def reachable(host):
    try:
        response = requests.get(f"https://{host}/manifest.webmanifest", timeout=12)
        return response.ok and response.json().get("short_name") == "Вижу класс"
    except (requests.RequestException, ValueError):
        return False


def publish(host):
    url = f"https://{host}"
    route = {"source": "/", "destination": url, "permanent": False}
    config = {"redirects": [route]}
    VERCEL_CONFIG.write_text(json.dumps(config), encoding="utf-8")
    npx = shutil.which("npx.cmd")
    if npx is None:
        raise RuntimeError("npx.cmd is unavailable")
    subprocess.run(
        [npx, "--yes", "vercel@69.5.1", "deploy", "--prod", "--yes"],
        cwd=DEPLOY,
        timeout=100,
        check=True,
    )


def connect():
    addresses = sorted(
        {
            entry[4][0]
            for entry in socket.getaddrinfo(
                "localhost.run", 22, family=socket.AF_INET, type=socket.SOCK_STREAM
            )
        }
    )
    for address in addresses:
        log = PRIVATE / "managed-tunnel.out"
        errors = PRIVATE / "managed-tunnel.err"
        with log.open("wb") as out, errors.open("wb") as err:
            process = subprocess.Popen(
                [
                    "ssh.exe",
                    "-T",
                    "-o",
                    "ConnectTimeout=8",
                    "-o",
                    "HostKeyAlias=localhost.run",
                    "-o",
                    "BatchMode=yes",
                    "-o",
                    "StrictHostKeyChecking=yes",
                    "-o",
                    f"UserKnownHostsFile={PRIVATE / 'tunnel-known-hosts'}",
                    "-o",
                    "ExitOnForwardFailure=yes",
                    "-o",
                    "ServerAliveInterval=20",
                    "-o",
                    "ServerAliveCountMax=3",
                    "-o",
                    "IdentityAgent=none",
                    "-R",
                    "80:127.0.0.1:8717",
                    f"nokey@{address}",
                ],
                stdout=out,
                stderr=err,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        deadline = time.monotonic() + 18
        while process.poll() is None and time.monotonic() < deadline:
            if newest_host(log):
                return process, log
            time.sleep(1)
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)
    return None, None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pid", type=int)
    parser.add_argument("--log", type=Path)
    args = parser.parse_args()
    if bool(args.pid) != bool(args.log):
        parser.error("--pid and --log must be supplied together")
    if not (DEPLOY / ".vercel" / "project.json").is_file():
        raise SystemExit("Vercel project is not linked in .private/vizhu-klass")
    process = None
    log = args.log
    if args.pid and psutil.pid_exists(args.pid):
        process = psutil.Process(args.pid)
        if process.name().lower() != "ssh.exe":
            raise SystemExit("Expected an SSH tunnel process")
    try:
        published_host = PUBLISHED_HOST.read_text(encoding="ascii").strip()
    except OSError:
        published_host = ""
    next_attempt = 0
    current_host = ""
    while True:
        alive = process is not None and psutil.pid_exists(process.pid)
        if not alive:
            try:
                process, log = connect()
            except OSError as error:
                print(f"SSH reconnect: {error}", flush=True)
                process = None
            if process is None:
                time.sleep(25)
                continue
        host = newest_host(log)
        if host and host != current_host:
            configure_host(host)
            current_host = host
            next_attempt = 0
            print(f"Tunnel address: https://{host}", flush=True)
        if host and host != published_host and time.monotonic() >= next_attempt:
            next_attempt = time.monotonic() + 35
            if reachable(host):
                try:
                    publish(host)
                    published_host = host
                    PUBLISHED_HOST.write_text(host + "\n", encoding="ascii")
                except (OSError, subprocess.SubprocessError) as error:
                    print(f"Vercel retry: {error}", flush=True)
        time.sleep(5)


if __name__ == "__main__":
    main()

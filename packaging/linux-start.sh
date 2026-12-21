#!/bin/sh
set -eu
umask 077
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$root/app"
run() {
  env PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONHOME="$root" LD_LIBRARY_PATH="$root/lib:$root/app/llama" PATH="$root/bin:$PATH" TESSDATA_PREFIX="$root/tessdata" VIZU_DESKTOP=1 YOLO_OFFLINE=true YOLO_CONFIG_DIR="$root/app/.private" "$root/bin/python" -s -X utf8 "$@"
}
if [ "${1:-}" = --test ]; then run "$2"; exit; fi
if [ "${1:-}" = --server ]; then
  exec 9>.private/linux.lock
  flock -n 9 || exit 0
  run app.py
  exit
fi
nohup "$root/start" --server </dev/null >.private/start.log 2>&1 &
if run -c '
import time, urllib.request
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
for n in range(120):
    try:
        if opener.open("http://127.0.0.1:18716/manifest.webmanifest", timeout=1).headers.get("X-Vizu")=="desktop":
            break
    except OSError: pass
    time.sleep(0.5)
else: raise SystemExit(1)
'; then
  echo "Вижу класс — http://127.0.0.1:18716/"
  xdg-open http://127.0.0.1:18716/ || true
else
  echo "Ошибка запуска. Журналы в $root/app/.private" >&2
  exit 1
fi

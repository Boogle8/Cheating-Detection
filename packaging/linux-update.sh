#!/bin/sh
set -eu
umask 077
if [ "$(id -u)" = 0 ]; then echo "Запустите без sudo."; exit 1; fi
base=${XDG_DATA_HOME:-"$HOME/.local/share"}
dest=${VIZU_DIR:-"$base/vizuclass"}
shortcut="$base/applications/vizuclass.desktop"
if [ -z "${VIZU_DIR:-}" ] && [ -f "$shortcut" ]; then
    from_menu=$(sed -n 's|^Exec="\(.*\)/start"$|\1|p' "$shortcut")
    if [ -n "$from_menu" ]; then dest=$from_menu; fi
fi
app="$dest/app"
if [ ! -x "$dest/start" ] || [ ! -f "$app/vision.py" ] || [ ! -f "$app/linux-packages.txt" ]; then
    echo "Вижу класс не найден. Укажите папку установки через VIZU_DIR."; exit 1
fi
exec 9>"$app/.private/linux.lock"
flock -n 9 || { echo "Нажмите «Завершить работу» в приложении и повторите обновление."; exit 1; }
if grep -q '^stride = 1 if linux' "$app/vision.py"; then echo "Обновление уже установлено."; exit 0; fi
grep -Eq '^stride = (30|5 if sys.platform)' "$app/vision.py" || { echo "Требуется версия 0.1.1 или 0.1.2"; exit 1; }
backup=$(mktemp -d "$app/.private/before-013.XXXXXX")
mkdir "$backup/new"
line=$(awk '/^__ARCHIVE__$/ {print NR+1; exit}' "$0")
tail -n +"$line" "$0" | tar -xzf - -C "$backup/new"
for f in app.py vision.py index.html; do
    test -s "$backup/new/$f"
    cp "$app/$f" "$backup/$f"
done
for f in realtime.py .private/fast.onnx app.py index.html vision.py; do mv "$backup/new/$f" "$app/$f"; done
echo "Готово. Запустите «Вижу класс» из меню приложений. Анализ каждого кадра до 30 кадр/с."
echo "Резервная копия: $backup"
exit 0
__ARCHIVE__

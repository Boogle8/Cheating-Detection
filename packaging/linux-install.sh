#!/bin/sh
set -eu
umask 077
if [ "$(uname -sm)" != "Linux x86_64" ]; then echo "Нужен Linux x86_64"; exit 1; fi
if [ "$(id -u)" = 0 ]; then echo "Запустите без sudo"; exit 1; fi
base=${XDG_DATA_HOME:-"$HOME/.local/share"}
dest=${VIZU_DIR:-"$base/vizuclass"}
mkdir -p "$dest" "$base/applications"
dest=$(cd "$dest" && pwd)
if [ -e "$dest/app/.private/linux.lock" ] && ! flock -n "$dest/app/.private/linux.lock" true; then echo "Сначала завершите работу приложения."; exit 1; fi
if [ "$(df -Pk "$dest" | awk 'END {print $4}')" -lt 2600000 ]; then echo "Недостаточно места в $dest. Нужно 2,7 ГБ."; exit 1; fi
echo "Устанавливаю Вижу класс в $dest…"
line=$(awk '/^__ARCHIVE__$/ {print NR+1; exit}' "$0")
tail -n +"$line" "$0" | tar -ixzf - -C "$dest"
chmod +x "$dest/start"
cat > "$base/applications/vizuclass.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Вижу класс
Exec="$dest/start"
Icon=$dest/app/512.png
Terminal=false
Categories=Education;
EOF
echo "Готово. Для следующего запуска откройте «Вижу класс» в меню приложений."
if [ "${1:-}" != --no-start ]; then "$dest/start"; fi
exit 0
__ARCHIVE__

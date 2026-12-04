#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_SCRIPT="${SCRIPT_DIR}/attack-shark-config.py"
UDEV_SRC="${SCRIPT_DIR}/70-attack-shark-mouse.rules"
UDEV_DST="/etc/udev/rules.d/70-attack-shark-mouse.rules"
DESKTOP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
DESKTOP_FILE="${DESKTOP_DIR}/attack-shark-config.desktop"

echo "==> Проверка Python и PyQt6..."
if ! python3 -c "import PyQt6" >/dev/null 2>&1; then
    echo "ОШИБКА: PyQt6 не установлен."
    echo "Установите системный пакет (Arch: sudo pacman -S python-pyqt6, Debian/Ubuntu: sudo apt install python3-pyqt6, Fedora: sudo dnf install python3-pyqt6)"
    echo "или через pip: pip install -r \"${SCRIPT_DIR}/requirements.txt\""
    exit 1
fi

chmod +x "${APP_SCRIPT}" "${SCRIPT_DIR}/compx_protocol.py"

echo "==> Установка udev-правила (${UDEV_DST})..."
sudo install -m 644 "${UDEV_SRC}" "${UDEV_DST}"
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=hidraw

echo "==> Создание ярлыка в меню приложений (${DESKTOP_FILE})..."
mkdir -p "${DESKTOP_DIR}"
cat > "${DESKTOP_FILE}" <<EOF
[Desktop Entry]
Type=Application
Name=Attack Shark Configurator
GenericName=Настройки мыши Attack Shark
Comment=Настройка DPI, частоты опроса, LOD и параметров сенсора мыши Attack Shark
Exec=/usr/bin/python3 "${APP_SCRIPT}"
Icon=input-mouse
Terminal=false
Categories=Settings;HardwareSettings;Utility;
Keywords=mouse;dpi;polling;attack shark;compx;
StartupNotify=true
EOF

command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "${DESKTOP_DIR}" || true
command -v kbuildsycoca6 >/dev/null 2>&1 && kbuildsycoca6 --noincremental >/dev/null 2>&1 || true

echo "Готово! Запускай через меню приложений («Attack Shark Configurator») или:"
echo "  python3 \"${APP_SCRIPT}\""

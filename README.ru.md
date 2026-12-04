# Attack Shark Configurator (Linux)

[English](README.md) | **Русский**

Графический конфигуратор (PyQt6) для беспроводных мышей **Attack Shark** на базе контроллера **Compx (USB VID `0x3554`)** и сенсора **PAW3950** под Linux. Работает напрямую через `/dev/hidraw*` без Wine и официального ПО под Windows.

## Возможности
- **Частота опроса (Polling Rate):** `125` / `250` / `500` / `1000` / `2000` / `4000` / `8000` Гц.
- **Ступени DPI:** `1–8` активных ступеней, диапазон `50–42 000 DPI` (шаг 50 до 30 000 и 100 выше), выбор активной ступени, раздельные оси X/Y, настройка RGB-цвета индикатора каждой ступени.
- **Сенсор и клики:** высота отрыва (`LOD`: 0.7 / 1.0 / 2.0 мм), `Debounce` (0–30 мс), режим сенсора (`LP` / `HP` / `OC`), `Motion Sync`, `Angle Snapping`, `Ripple Control`.
- **Питание:** настройка таймера перехода в сон (`10 сек – 30 мин`) + отображение текущего заряда и напряжения батареи.
- **Языки интерфейса:** встроенный переключатель **English / Русский** (`EN` / `RU`) в шапке окна с сохранением выбора.
- **Безопасность:**
  - Автоматический бэкап исходного EEPROM (`backups/eeprom_initial.bin`), ручной бэкап и восстановление.
  - Записываются **только изменённые регистры**, после чего память мыши перечитывается для проверки.

## Зависимости
- **OS:** Linux (ядро с `hidraw`, `udev`)
- **Python:** `>= 3.10`
- **Библиотека:** `PyQt6 >= 6.4.0` (других сторонних Python-пакетов не требуется — HID работает на стандартных `os`/`select`)

### Установка зависимостей
- **Arch / EndeavourOS / Manjaro:**
  ```bash
  sudo pacman -S python python-pyqt6
  ```
- **Debian / Ubuntu / Mint:**
  ```bash
  sudo apt install python3 python3-pyqt6
  ```
- **Fedora:**
  ```bash
  sudo dnf install python3 python3-pyqt6
  ```
- **Или через pip / venv:**
  ```bash
  pip install -r requirements.txt
  ```

## Быстрая установка
```bash
git clone https://github.com/Giraf1k/attack-shark-config.git ~/attack-shark-config
cd ~/attack-shark-config
chmod +x install.sh
./install.sh
```
Скрипт `install.sh` установит `udev`-правило в `/etc/udev/rules.d/70-attack-shark-mouse.rules` (для доступа к `/dev/hidraw*` без `root`) и добавит ярлык **Attack Shark Configurator** в меню приложений.

> **Важно про номер udev-правила:** файл должен начинаться с числа `< 73` (здесь `70-...`), чтобы системное правило `73-seat-late.rules` успело выдать ACL-права по `TAG+="uaccess"`.

## Запуск вручную
```bash
python3 ./attack-shark-config.py
```

## Структура проекта
- `attack-shark-config.py` — GUI-приложение (PyQt6).
- `compx_protocol.py` — чистая Python-библиотека протокола Compx (`0xFF02`, Report ID `0x08`, EEPROM `0x0000–0x00BF`).
- `70-attack-shark-mouse.rules` — udev-правило для VID `3554`.
- `install.sh` — скрипт установки udev-правила и `.desktop`-ярлыка.
- `requirements.txt` — Python-зависимости.
- `backups/` — локальные дампы EEPROM (исключены из Git через `.gitignore`).

## Связанный проект
Нужен индикатор заряда мыши в системном трее? Смотри [attack-shark-tray](https://github.com/Giraf1k/attack-shark-tray).

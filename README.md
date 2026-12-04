# Attack Shark Configurator (Linux)

**English** | [Русский](README.ru.md)

Native Linux GUI configurator (PyQt6) for **Attack Shark** wireless gaming mice built on the **Compx controller (USB VID `0x3554`)** with a **PAW3950** sensor. Communicates directly over `/dev/hidraw*` — no Wine, VM, or official Windows software required.

## Features
- **Polling Rate:** `125` / `250` / `500` / `1000` / `2000` / `4000` / `8000` Hz.
- **DPI Stages:** `1–8` active stages, `50–42,000 DPI` range (step 50 up to 30,000 and step 100 above), active stage selector, optional independent X/Y axes, and per-stage RGB LED indicator color picker.
- **Sensor & Clicks:** Lift-Off Distance (`LOD`: 0.7 / 1.0 / 2.0 mm), `Debounce` time (0–30 ms), sensor performance mode (`LP` / `HP` / `OC`), `Motion Sync`, `Angle Snapping`, and `Ripple Control`.
- **Power:** Idle sleep timer (`10 s – 30 min`) plus live battery percentage and cell voltage readout.
- **Interface Languages:** Built-in **English / Russian** switcher (`EN` / `RU`) in the top bar with saved preference.
- **Safety:**
  - Automatically saves an initial raw EEPROM backup (`backups/eeprom_initial.bin`), with manual Backup & Restore buttons.
  - Performs **diff-only writes** (only modified EEPROM registers are written), followed by automatic read-back verification.

## Requirements
- **OS:** Linux (with `hidraw` and `udev`)
- **Python:** `>= 3.10`
- **Library:** `PyQt6 >= 6.4.0` (no other third-party Python packages needed — HID I/O uses standard `os` / `select`)

### Installing Dependencies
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
- **Or via pip / venv:**
  ```bash
  pip install -r requirements.txt
  ```

## Quick Install
```bash
git clone https://github.com/Giraf1k/attack-shark-config.git ~/attack-shark-config
cd ~/attack-shark-config
chmod +x install.sh
./install.sh
```
`install.sh` installs the `udev` rule to `/etc/udev/rules.d/70-attack-shark-mouse.rules` (granting non-root access to `/dev/hidraw*`) and creates an **Attack Shark Configurator** desktop entry in your application launcher.

> **Note on udev rule numbering:** The rule filename must start with a number `< 73` (`70-...` here) so `73-seat-late.rules` applies the user ACL via `TAG+="uaccess"`.

## Running Manually
```bash
python3 ./attack-shark-config.py
```

## Project Structure
- `attack-shark-config.py` — PyQt6 desktop configurator.
- `compx_protocol.py` — Pure-Python Compx HID/EEPROM protocol library (`Usage Page 0xFF02`, Report ID `0x08`, EEPROM `0x0000–0x00BF`).
- `70-attack-shark-mouse.rules` — `udev` rule for USB VID `3554`.
- `install.sh` — Installer for the `udev` rule and `.desktop` launcher.
- `requirements.txt` — Python dependencies.
- `backups/` — Local EEPROM dumps (ignored by Git via `.gitignore`).

## Companion Project
Looking for a system tray battery indicator? Check out [attack-shark-tray](https://github.com/Giraf1k/attack-shark-tray).

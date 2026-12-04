#!/usr/bin/env python3
"""
PyQt6 GUI configurator for Attack Shark / Compx wireless mice (VID 0x3554).
Reads and writes onboard EEPROM settings safely (diff-only writes + readback verification).
Supports English and Russian UI with persistent language selection.
"""

from __future__ import annotations

import copy
import os
import signal
import sys
import time
from typing import Optional

from PyQt6.QtCore import QLocale, QSettings, QThread, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import compx_protocol as cp

BACKUP_DIR = os.path.join(SCRIPT_DIR, "backups")

# Piecewise slider curve so 50..3200 DPI has fine visual control
SLIDER_MAX = 1000

TRANSLATIONS: dict[str, dict[str, str]] = {
    "en": {
        "window_title": "Attack Shark Configurator",
        "searching": "Searching for mouse...",
        "firmware_part": " • Firmware {fw}",
        "volt_unit": "V",
        "btn_refresh": "Refresh",
        "tip_refresh": "Read current settings from mouse memory",
        "btn_backup": "Backup…",
        "tip_backup": "Save raw mouse EEPROM dump to a file",
        "btn_restore": "Restore…",
        "tip_restore": "Restore mouse settings from a saved EEPROM dump",
        "tip_lang": "Interface language / Язык интерфейса",
        "tab_dpi_poll": "DPI & Polling Rate",
        "tab_sensor_power": "Sensor & Power",
        "connecting": "Connecting to mouse...",
        "btn_revert": "Revert changes",
        "btn_apply": "Apply to mouse",
        "sec_polling": "Polling Rate",
        "hz_unit": "Hz",
        "poll_hint": "1000 Hz (1 ms) is optimal for battery life. 2K–8K Hz lowers latency at the cost of faster battery drain.",
        "sec_dpi": "DPI Stages (50 – 42,000)",
        "chk_split_xy": "Independent X / Y",
        "lbl_stages": "Stages:",
        "tip_dpi_dec": "Decrease active DPI stage count",
        "tip_dpi_inc": "Add DPI stage (up to 8)",
        "tip_stage_radio": "Set this DPI stage as active",
        "tip_stage_color": "Pick DPI indicator LED color",
        "dlg_stage_color": "DPI Stage #{n} Indicator Color",
        "dpi_hint": "Step 50 DPI (up to 30,000) and 100 DPI (30,100 – 42,000). Click a color swatch to change the LED indicator color.",
        "sec_sensor": "Sensor & Clicks",
        "lbl_lod": "Lift-Off Distance (LOD):",
        "mm_unit": "mm",
        "lbl_sensor_mode": "Sensor Mode:",
        "mode_lp": "LP (Low Power)",
        "mode_hp": "HP (High Performance)",
        "mode_oc": "OC (Overclock / Corded)",
        "lbl_debounce": "Debounce Time:",
        "ms_suffix": " ms",
        "chk_motion_sync": "Motion Sync — synchronize sensor sampling with USB polling (smoother tracking)",
        "chk_angle_snap": "Angle Snapping — straighten horizontal/vertical cursor paths",
        "chk_ripple": "Ripple Control — filter micro-jitter at high DPI levels",
        "sec_power": "Power Saving",
        "lbl_sleep": "Idle sleep timeout:",
        "sec_suffix": " s",
        "unit_s": "s",
        "unit_min": "min",
        "status_reading": "Reading configuration from mouse...",
        "status_read_ok": "✓ Configuration loaded from mouse",
        "status_synced": "✓ Synced with mouse",
        "status_dirty": "● Unsaved changes: {count} ({names})",
        "status_more": " and {n} more",
        "status_writing": "Writing changes to mouse ({count} items)...",
        "status_written": "✓ Written and verified ({count} changes)",
        "status_write_err": "Write error: {err}",
        "status_read_err": "Error: {err}",
        "status_backup_ok": "✓ Backup saved: {name}",
        "status_restoring": "Restoring settings from backup...",
        "err_not_found": "Attack Shark mouse (VID 3554) not found. Check receiver or cable connection.",
        "err_perm": "Permission denied for {dev}. Check udev rule /etc/udev/rules.d/70-attack-shark-mouse.rules",
        "err_read_generic": "Failed to read configuration from mouse.",
        "err_timeout_read": "Mouse did not respond while reading EEPROM. Make sure it is awake (move the mouse) and try again.",
        "err_timeout_write": "Mouse did not acknowledge EEPROM write. Move the mouse to wake it and try again.",
        "dlg_read_err_title": "Mouse Read Error",
        "dlg_write_err_title": "Mouse Write Error",
        "dlg_save_backup": "Save EEPROM Backup",
        "dlg_save_err": "Save Error",
        "dlg_open_backup": "Select EEPROM Backup File",
        "dlg_file_filter": "EEPROM dump (*.bin);;All files (*)",
        "dlg_file_read_err": "File Read Error",
        "dlg_invalid_file": "Invalid File",
        "dlg_invalid_size": "File size is {got} bytes (expected {need}).",
        "dlg_restore_title": "Restore",
        "dlg_restore_same": "Settings in this backup already match the mouse.",
        "dlg_restore_confirm_title": "Confirm Restore",
        "dlg_restore_confirm_body": "Write settings from {name} to mouse memory ({count} changes)?",
        "rec_polling": "Polling Rate",
        "rec_dpi_count": "DPI Stage Count",
        "rec_dpi_active": "Active DPI Stage",
        "rec_lod": "LOD",
        "rec_dpi_stage": "DPI Stage #{n}",
        "rec_dpi_color": "DPI Color #{n}",
        "rec_debounce": "Debounce",
        "rec_motion_sync": "Motion Sync",
        "rec_sleep": "Sleep Timeout",
        "rec_angle_snap": "Angle Snapping",
        "rec_ripple": "Ripple Control",
        "rec_sensor_mode": "Sensor Mode",
    },
    "ru": {
        "window_title": "Attack Shark Configurator",
        "searching": "Поиск мыши...",
        "firmware_part": " • Прошивка {fw}",
        "volt_unit": "В",
        "btn_refresh": "Перечитать",
        "tip_refresh": "Считать текущие настройки из памяти мыши",
        "btn_backup": "Бэкап…",
        "tip_backup": "Сохранить дамп EEPROM мыши в файл",
        "btn_restore": "Восстановить…",
        "tip_restore": "Восстановить настройки мыши из сохранённого дампа EEPROM",
        "tip_lang": "Язык интерфейса / Interface language",
        "tab_dpi_poll": "DPI и частота опроса",
        "tab_sensor_power": "Сенсор и питание",
        "connecting": "Подключение к мыши...",
        "btn_revert": "Отменить изменения",
        "btn_apply": "Применить к мыши",
        "sec_polling": "Частота опроса (Polling Rate)",
        "hz_unit": "Гц",
        "poll_hint": "1000 Гц (1 мс) — оптимальный баланс для батареи. 2K–8K Гц снижают задержку, но быстрее разряжают мышь.",
        "sec_dpi": "Ступени DPI (50 – 42 000)",
        "chk_split_xy": "Раздельные X / Y",
        "lbl_stages": "Ступеней:",
        "tip_dpi_dec": "Убавить количество активных ступеней DPI",
        "tip_dpi_inc": "Добавить ступень DPI (до 8)",
        "tip_stage_radio": "Сделать эту ступень DPI активной",
        "tip_stage_color": "Выбрать цвет индикатора DPI",
        "dlg_stage_color": "Цвет индикатора DPI #{n}",
        "dpi_hint": "Шаг 50 DPI (до 30 000) и 100 DPI (30 100 – 42 000). Клик по цветному квадрату меняет цвет индикатора ступени.",
        "sec_sensor": "Сенсор и клики",
        "lbl_lod": "Высота отрыва (LOD):",
        "mm_unit": "мм",
        "lbl_sensor_mode": "Режим сенсора:",
        "mode_lp": "LP (Энергосбережение)",
        "mode_hp": "HP (Высокая производительность)",
        "mode_oc": "OC (Максимальный / Corded)",
        "lbl_debounce": "Время дребезга (Debounce):",
        "ms_suffix": " мс",
        "chk_motion_sync": "Motion Sync — синхронизация сенсора с частотой USB (плавнее трекинг)",
        "chk_angle_snap": "Angle Snapping — программное выпрямление горизонтальных/вертикальных линий",
        "chk_ripple": "Ripple Control — сглаживание дрожания на высоком DPI",
        "sec_power": "Энергосбережение",
        "lbl_sleep": "Переход в сон при бездействии:",
        "sec_suffix": " сек",
        "unit_s": "сек",
        "unit_min": "мин",
        "status_reading": "Чтение конфигурации с мыши...",
        "status_read_ok": "✓ Конфигурация считана с мыши",
        "status_synced": "✓ Синхронизировано с мышью",
        "status_dirty": "● Несохранённых изменений: {count} ({names})",
        "status_more": " и ещё {n}",
        "status_writing": "Запись изменений в мышь ({count} параметров)...",
        "status_written": "✓ Записано и проверено ({count} изм.)",
        "status_write_err": "Ошибка записи: {err}",
        "status_read_err": "Ошибка: {err}",
        "status_backup_ok": "✓ Бэкап сохранён: {name}",
        "status_restoring": "Восстановление настроек из бэкапа...",
        "err_not_found": "Мышь Attack Shark (VID 3554) не найдена. Проверь подключение ресивера/кабеля.",
        "err_perm": "Нет прав доступа к {dev}. Проверь udev-правило /etc/udev/rules.d/70-attack-shark-mouse.rules",
        "err_read_generic": "Не удалось прочитать конфигурацию с мыши.",
        "err_timeout_read": "Нет ответа от мыши при чтении EEPROM. Убедись, что мышь не спит (пошевели ею) и попробуй снова.",
        "err_timeout_write": "Мышь не подтвердила запись в EEPROM. Пошевели мышкой и попробуй снова.",
        "dlg_read_err_title": "Ошибка чтения мыши",
        "dlg_write_err_title": "Ошибка записи в мышь",
        "dlg_save_backup": "Сохранить бэкап EEPROM",
        "dlg_save_err": "Ошибка сохранения",
        "dlg_open_backup": "Выбрать файл бэкапа EEPROM",
        "dlg_file_filter": "Дамп EEPROM (*.bin);;Все файлы (*)",
        "dlg_file_read_err": "Ошибка чтения файла",
        "dlg_invalid_file": "Некорректный файл",
        "dlg_invalid_size": "Размер файла {got} байт (нужно {need}).",
        "dlg_restore_title": "Восстановление",
        "dlg_restore_same": "Настройки в бэкапе уже совпадают с мышью.",
        "dlg_restore_confirm_title": "Подтверждение восстановления",
        "dlg_restore_confirm_body": "Записать настройки из {name} в память мыши ({count} изм.)?",
        "rec_polling": "Частота опроса",
        "rec_dpi_count": "Количество ступеней DPI",
        "rec_dpi_active": "Активная ступень DPI",
        "rec_lod": "Высота отрыва (LOD)",
        "rec_dpi_stage": "DPI ступень #{n}",
        "rec_dpi_color": "Цвет DPI #{n}",
        "rec_debounce": "Debounce",
        "rec_motion_sync": "Motion Sync",
        "rec_sleep": "Время до сна",
        "rec_angle_snap": "Angle Snapping",
        "rec_ripple": "Ripple Control",
        "rec_sensor_mode": "Режим сенсора",
    },
}


def detect_default_language() -> str:
    loc = QLocale.system().name().lower()
    if loc.startswith(("ru", "uk", "be")):
        return "ru"
    return "en"


def tr(lang: str, key: str, **kwargs) -> str:
    table = TRANSLATIONS.get(lang, TRANSLATIONS["en"])
    text = table.get(key, TRANSLATIONS["en"].get(key, key))
    return text.format(**kwargs) if kwargs else text


def localize_record_label(lang: str, addr: int, fallback: str) -> str:
    fixed = {
        cp.ADDR_POLLING: "rec_polling",
        cp.ADDR_DPI_COUNT: "rec_dpi_count",
        cp.ADDR_DPI_ACTIVE: "rec_dpi_active",
        cp.ADDR_LOD: "rec_lod",
        cp.ADDR_DEBOUNCE: "rec_debounce",
        cp.ADDR_MOTION_SYNC: "rec_motion_sync",
        cp.ADDR_SLEEP: "rec_sleep",
        cp.ADDR_ANGLE_SNAP: "rec_angle_snap",
        cp.ADDR_RIPPLE: "rec_ripple",
        cp.ADDR_SENSOR_MODE: "rec_sensor_mode",
    }
    if addr in fixed:
        return tr(lang, fixed[addr])
    if cp.ADDR_DPI_TABLE <= addr < cp.ADDR_DPI_TABLE + cp.DPI_SLOTS * 4:
        idx = (addr - cp.ADDR_DPI_TABLE) // 4 + 1
        return tr(lang, "rec_dpi_stage", n=idx)
    if cp.ADDR_DPI_COLORS <= addr < cp.ADDR_DPI_COLORS + cp.DPI_SLOTS * 4:
        idx = (addr - cp.ADDR_DPI_COLORS) // 4 + 1
        return tr(lang, "rec_dpi_color", n=idx)
    return fallback


def dpi_to_slider(dpi: int) -> int:
    d = max(cp.DPI_MIN, min(cp.DPI_MAX, int(dpi)))
    if d <= 3200:
        return round((d - 50) / (3200 - 50) * 600)
    if d <= 16000:
        return 600 + round((d - 3200) / (16000 - 3200) * 250)
    return 850 + round((d - 16000) / (42000 - 16000) * 150)


def slider_to_dpi(pos: int) -> int:
    p = max(0, min(SLIDER_MAX, int(pos)))
    if p <= 600:
        raw = 50 + (p / 600.0) * (3200 - 50)
    elif p <= 850:
        raw = 3200 + ((p - 600) / 250.0) * (16000 - 3200)
    else:
        raw = 16000 + ((p - 850) / 150.0) * (42000 - 16000)
    return cp.snap_dpi(round(raw))


DARK_STYLE = """
QMainWindow, QWidget {
    background-color: #1b1e23;
    color: #e5e9f0;
    font-size: 13px;
}
QFrame#Card {
    background-color: #23272e;
    border: 1px solid #323844;
    border-radius: 10px;
}
QFrame#StageRow {
    background-color: #1f2329;
    border: 1px solid #2e3440;
    border-radius: 8px;
}
QFrame#StageRow[active="true"] {
    background-color: #1e2a38;
    border: 1px solid #3daee9;
}
QLabel#Title {
    font-size: 18px;
    font-weight: 700;
    color: #ffffff;
}
QLabel#SectionTitle {
    font-size: 14px;
    font-weight: 700;
    color: #eceff4;
}
QLabel#Muted {
    color: #9aa5b1;
    font-size: 12px;
}
QLabel#BatteryBadge {
    background-color: #1c242c;
    border: 1px solid #323844;
    border-radius: 8px;
    padding: 6px 12px;
    font-weight: 600;
}
QTabWidget::pane {
    border: none;
    background: transparent;
}
QTabBar::tab {
    background-color: #23272e;
    color: #9aa5b1;
    border: 1px solid #323844;
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 8px 18px;
    margin-right: 4px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background-color: #2b313b;
    color: #ffffff;
    border-color: #3daee9;
}
QPushButton {
    background-color: #2b313b;
    color: #e5e9f0;
    border: 1px solid #3c4452;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #353c49;
    border-color: #525d70;
}
QPushButton:pressed {
    background-color: #252a33;
}
QPushButton:disabled {
    color: #636d7a;
    background-color: #20242b;
    border-color: #2b303a;
}
QPushButton#PillBtn {
    padding: 7px 14px;
    border-radius: 7px;
    font-weight: 600;
}
QPushButton#PillBtn:checked {
    background-color: #2980b9;
    border-color: #3daee9;
    color: #ffffff;
}
QPushButton#PrimaryBtn {
    background-color: #2980b9;
    border-color: #3daee9;
    color: #ffffff;
    padding: 8px 18px;
    font-weight: 700;
}
QPushButton#PrimaryBtn:hover {
    background-color: #3498db;
}
QPushButton#PrimaryBtn:disabled {
    background-color: #24323f;
    border-color: #2c3e50;
    color: #6f8191;
}
QSpinBox, QComboBox {
    background-color: #181b20;
    color: #eceff4;
    border: 1px solid #3c4452;
    border-radius: 6px;
    padding: 4px 8px;
}
QSpinBox:focus, QComboBox:focus {
    border-color: #3daee9;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #16191e;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: #3daee9;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #eceff4;
    border: 2px solid #3daee9;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 8px;
}
QCheckBox, QRadioButton {
    spacing: 8px;
}
QScrollArea {
    border: none;
    background: transparent;
}
"""


class ReadWorker(QThread):
    loaded = pyqtSignal(object, object)  # (DeviceInfo, MouseConfig)
    failed = pyqtSignal(str)

    def __init__(self, lang: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.lang = lang

    def run(self) -> None:
        devs = cp.find_compx_hidraw_devices()
        if not devs:
            self.failed.emit(tr(self.lang, "err_not_found"))
            return

        last_err = ""
        for dev_path, name, vid_pid in devs:
            try:
                with cp.CompxHidClient(dev_path) as cli:
                    raw = cli.read_eeprom()
                    bat = cli.query_battery()
                    fw = cli.query_firmware_version()
                info = cp.DeviceInfo(
                    device_path=dev_path,
                    product_name=name,
                    vid_pid=vid_pid,
                    firmware_version=fw,
                    battery=bat,
                )
                cfg = cp.MouseConfig.from_eeprom(raw)
                self.loaded.emit(info, cfg)
                return
            except PermissionError:
                last_err = tr(self.lang, "err_perm", dev=dev_path)
            except TimeoutError:
                last_err = tr(self.lang, "err_timeout_read")
            except Exception as exc:
                last_err = str(exc)

        self.failed.emit(last_err or tr(self.lang, "err_read_generic"))


class WriteWorker(QThread):
    done = pyqtSignal(object, object, int)  # (DeviceInfo, MouseConfig, written_count)
    failed = pyqtSignal(str)

    def __init__(
        self,
        dev_path: str,
        records: list[tuple[int, bytes, str]],
        info: cp.DeviceInfo,
        lang: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.dev_path = dev_path
        self.records = records
        self.info = info
        self.lang = lang

    def run(self) -> None:
        try:
            with cp.CompxHidClient(self.dev_path) as cli:
                for addr, data, _label in self.records:
                    cli.write_eeprom_record(addr, data)
                # Read back to verify hardware applied the changes
                raw = cli.read_eeprom()
                bat = cli.query_battery()
                fw = cli.query_firmware_version()
            updated_info = cp.DeviceInfo(
                device_path=self.dev_path,
                product_name=self.info.product_name,
                vid_pid=self.info.vid_pid,
                firmware_version=fw or self.info.firmware_version,
                battery=bat or self.info.battery,
            )
            cfg = cp.MouseConfig.from_eeprom(raw)
            self.done.emit(updated_info, cfg, len(self.records))
        except TimeoutError:
            self.failed.emit(tr(self.lang, "err_timeout_write"))
        except Exception as exc:
            self.failed.emit(str(exc))


class DpiStageRow(QFrame):
    changed = pyqtSignal()
    selected = pyqtSignal(int)

    def __init__(self, index: int, lang: str = "en", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.index = index
        self.lang = lang
        self.color: tuple[int, int, int] = (255, 0, 0)
        self._updating = False
        self._split_xy = False

        self.setObjectName("StageRow")
        self.setProperty("active", False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(10)

        self.radio = QRadioButton(f"#{index + 1}")
        self.radio.setFixedWidth(48)
        self.radio.toggled.connect(self._on_radio_toggled)
        layout.addWidget(self.radio)

        self.color_btn = QPushButton()
        self.color_btn.setFixedSize(26, 26)
        self.color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.color_btn.clicked.connect(self._pick_color)
        layout.addWidget(self.color_btn)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, SLIDER_MAX)
        self.slider.valueChanged.connect(self._on_slider_changed)
        layout.addWidget(self.slider, stretch=1)

        self.lbl_x = QLabel("X:")
        self.lbl_x.setObjectName("Muted")
        layout.addWidget(self.lbl_x)

        self.spin_x = QSpinBox()
        self.spin_x.setRange(cp.DPI_MIN, cp.DPI_MAX)
        self.spin_x.setSingleStep(50)
        self.spin_x.setSuffix(" DPI")
        self.spin_x.setFixedWidth(108)
        self.spin_x.valueChanged.connect(self._on_spin_x_changed)
        self.spin_x.editingFinished.connect(self._snap_spins)
        layout.addWidget(self.spin_x)

        self.lbl_y = QLabel("Y:")
        self.lbl_y.setObjectName("Muted")
        layout.addWidget(self.lbl_y)

        self.spin_y = QSpinBox()
        self.spin_y.setRange(cp.DPI_MIN, cp.DPI_MAX)
        self.spin_y.setSingleStep(50)
        self.spin_y.setSuffix(" DPI")
        self.spin_y.setFixedWidth(108)
        self.spin_y.valueChanged.connect(self._on_spin_y_changed)
        self.spin_y.editingFinished.connect(self._snap_spins)
        layout.addWidget(self.spin_y)

        self.set_split_xy(False)
        self._update_color_button()
        self.set_language(lang)

    def set_language(self, lang: str) -> None:
        self.lang = lang
        self.radio.setToolTip(tr(lang, "tip_stage_radio"))
        self.color_btn.setToolTip(tr(lang, "tip_stage_color"))

    def set_split_xy(self, split: bool) -> None:
        self._split_xy = split
        self.lbl_x.setVisible(split)
        self.lbl_y.setVisible(split)
        self.spin_y.setVisible(split)
        if not split and self.spin_y.value() != self.spin_x.value():
            self._updating = True
            self.spin_y.setValue(self.spin_x.value())
            self._updating = False

    def set_stage(self, stage: cp.DpiStage, active: bool) -> None:
        self._updating = True
        self.color = stage.color
        self.spin_x.setValue(stage.dpi_x)
        self.spin_y.setValue(stage.dpi_y)
        self.slider.setValue(dpi_to_slider(stage.dpi_x))
        self.radio.setChecked(active)
        self.set_active_style(active)
        self._update_color_button()
        self._updating = False

    def set_active_style(self, active: bool) -> None:
        self.setProperty("active", active)
        self.style().unpolish(self)
        self.style().polish(self)

    def get_stage(self) -> cp.DpiStage:
        dx = cp.snap_dpi(self.spin_x.value())
        dy = cp.snap_dpi(self.spin_y.value()) if self._split_xy else dx
        return cp.DpiStage(dpi_x=dx, dpi_y=dy, color=self.color)

    def _update_color_button(self) -> None:
        r, g, b = self.color
        self.color_btn.setStyleSheet(
            f"background-color: rgb({r}, {g}, {b}); "
            "border: 2px solid #4c566a; border-radius: 6px; padding: 0;"
        )

    def _pick_color(self) -> None:
        initial = QColor(*self.color)
        chosen = QColorDialog.getColor(
            initial, self, tr(self.lang, "dlg_stage_color", n=self.index + 1)
        )
        if chosen.isValid():
            self.color = (chosen.red(), chosen.green(), chosen.blue())
            self._update_color_button()
            self.changed.emit()

    def _on_radio_toggled(self, checked: bool) -> None:
        self.set_active_style(checked)
        if not self._updating and checked:
            self.selected.emit(self.index)
            self.changed.emit()

    def _on_slider_changed(self, pos: int) -> None:
        if self._updating:
            return
        dpi = slider_to_dpi(pos)
        self._updating = True
        self.spin_x.setValue(dpi)
        if not self._split_xy:
            self.spin_y.setValue(dpi)
        self._updating = False
        self.changed.emit()

    def _on_spin_x_changed(self, val: int) -> None:
        if self._updating:
            return
        self._updating = True
        self.slider.setValue(dpi_to_slider(val))
        if not self._split_xy:
            self.spin_y.setValue(val)
        self._updating = False
        self.changed.emit()

    def _on_spin_y_changed(self, _val: int) -> None:
        if self._updating:
            return
        self.changed.emit()

    def _snap_spins(self) -> None:
        self._updating = True
        sx = cp.snap_dpi(self.spin_x.value())
        self.spin_x.setValue(sx)
        self.slider.setValue(dpi_to_slider(sx))
        if self._split_xy:
            self.spin_y.setValue(cp.snap_dpi(self.spin_y.value()))
        else:
            self.spin_y.setValue(sx)
        self._updating = False
        self.changed.emit()


class AttackSharkConfigWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = QSettings("AttackShark", "Configurator")
        saved_lang = str(self.settings.value("language", "")).lower()
        self.lang = saved_lang if saved_lang in TRANSLATIONS else detect_default_language()

        self.resize(860, 680)
        self.setMinimumSize(740, 560)

        self.device_info: Optional[cp.DeviceInfo] = None
        self.base_config: Optional[cp.MouseConfig] = None
        self._loading_ui = False
        self._busy = False
        self._worker: Optional[QThread] = None

        self._build_ui()
        self._apply_language()
        QTimer.singleShot(100, self.read_from_mouse)

    def _t(self, key: str, **kwargs) -> str:
        return tr(self.lang, key, **kwargs)

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(16, 16, 16, 14)
        main_layout.setSpacing(12)

        # --- Header Card ---
        header_card = QFrame()
        header_card.setObjectName("Card")
        hdr = QHBoxLayout(header_card)
        hdr.setContentsMargins(16, 12, 16, 12)
        hdr.setSpacing(10)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.lbl_device_name = QLabel("ATTACK SHARK Mouse")
        self.lbl_device_name.setObjectName("Title")
        self.lbl_device_sub = QLabel()
        self.lbl_device_sub.setObjectName("Muted")
        title_col.addWidget(self.lbl_device_name)
        title_col.addWidget(self.lbl_device_sub)
        hdr.addLayout(title_col, stretch=1)

        self.lbl_battery = QLabel("🔋 —")
        self.lbl_battery.setObjectName("BatteryBadge")
        hdr.addWidget(self.lbl_battery)

        self.btn_refresh = QPushButton()
        self.btn_refresh.clicked.connect(self.read_from_mouse)
        hdr.addWidget(self.btn_refresh)

        self.btn_backup = QPushButton()
        self.btn_backup.clicked.connect(self.save_backup)
        hdr.addWidget(self.btn_backup)

        self.btn_restore = QPushButton()
        self.btn_restore.clicked.connect(self.restore_backup)
        hdr.addWidget(self.btn_restore)

        self.combo_lang = QComboBox()
        self.combo_lang.addItem("EN", "en")
        self.combo_lang.addItem("RU", "ru")
        self.combo_lang.setFixedWidth(64)
        self.combo_lang.setCursor(Qt.CursorShape.PointingHandCursor)
        lang_idx = self.combo_lang.findData(self.lang)
        if lang_idx >= 0:
            self.combo_lang.setCurrentIndex(lang_idx)
        self.combo_lang.currentIndexChanged.connect(self._on_language_changed)
        hdr.addWidget(self.combo_lang)

        main_layout.addWidget(header_card)

        # --- Tabs ---
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_dpi_polling_tab(), "")
        self.tabs.addTab(self._build_sensor_power_tab(), "")
        main_layout.addWidget(self.tabs, stretch=1)

        # --- Bottom Action Bar ---
        footer = QHBoxLayout()
        footer.setSpacing(10)

        self.lbl_status = QLabel()
        self.lbl_status.setObjectName("Muted")
        footer.addWidget(self.lbl_status, stretch=1)

        self.btn_revert = QPushButton()
        self.btn_revert.clicked.connect(self.revert_changes)
        self.btn_revert.setEnabled(False)
        footer.addWidget(self.btn_revert)

        self.btn_apply = QPushButton()
        self.btn_apply.setObjectName("PrimaryBtn")
        self.btn_apply.clicked.connect(self.apply_to_mouse)
        self.btn_apply.setEnabled(False)
        footer.addWidget(self.btn_apply)

        main_layout.addLayout(footer)

    def _build_dpi_polling_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(12)

        # Polling rate card
        poll_card = QFrame()
        poll_card.setObjectName("Card")
        poll_lay = QVBoxLayout(poll_card)
        poll_lay.setContentsMargins(16, 12, 16, 12)
        poll_lay.setSpacing(8)

        self.lbl_poll_title = QLabel()
        self.lbl_poll_title.setObjectName("SectionTitle")
        poll_lay.addWidget(self.lbl_poll_title)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.poll_group = QButtonGroup(self)
        self.poll_group.setExclusive(True)
        self.poll_buttons: dict[int, QPushButton] = {}
        for hz in cp.POLLING_RATES:
            btn = QPushButton()
            btn.setObjectName("PillBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.poll_group.addButton(btn, hz)
            self.poll_buttons[hz] = btn
            btn_row.addWidget(btn)
        self.poll_group.idToggled.connect(self._on_poll_toggled)
        poll_lay.addLayout(btn_row)

        self.lbl_poll_hint = QLabel()
        self.lbl_poll_hint.setObjectName("Muted")
        self.lbl_poll_hint.setWordWrap(True)
        poll_lay.addWidget(self.lbl_poll_hint)
        layout.addWidget(poll_card)

        # DPI stages card
        dpi_card = QFrame()
        dpi_card.setObjectName("Card")
        dpi_lay = QVBoxLayout(dpi_card)
        dpi_lay.setContentsMargins(16, 12, 16, 12)
        dpi_lay.setSpacing(10)

        top_row = QHBoxLayout()
        self.lbl_dpi_title = QLabel()
        self.lbl_dpi_title.setObjectName("SectionTitle")
        top_row.addWidget(self.lbl_dpi_title)
        top_row.addStretch()

        self.chk_split_xy = QCheckBox()
        self.chk_split_xy.toggled.connect(self._on_split_xy_toggled)
        top_row.addWidget(self.chk_split_xy)

        top_row.addSpacing(12)
        self.lbl_stages_caption = QLabel()
        top_row.addWidget(self.lbl_stages_caption)

        self.btn_dpi_dec = QPushButton("−")
        self.btn_dpi_dec.setFixedWidth(30)
        self.btn_dpi_dec.clicked.connect(lambda: self._change_dpi_count(-1))
        top_row.addWidget(self.btn_dpi_dec)

        self.lbl_dpi_count = QLabel("6")
        font_bold = QFont()
        font_bold.setBold(True)
        self.lbl_dpi_count.setFont(font_bold)
        self.lbl_dpi_count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_dpi_count.setFixedWidth(24)
        top_row.addWidget(self.lbl_dpi_count)

        self.btn_dpi_inc = QPushButton("+")
        self.btn_dpi_inc.setFixedWidth(30)
        self.btn_dpi_inc.clicked.connect(lambda: self._change_dpi_count(1))
        top_row.addWidget(self.btn_dpi_inc)

        dpi_lay.addLayout(top_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        stages_container = QWidget()
        stages_lay = QVBoxLayout(stages_container)
        stages_lay.setContentsMargins(0, 0, 4, 0)
        stages_lay.setSpacing(6)

        self.dpi_radio_group = QButtonGroup(self)
        self.dpi_radio_group.setExclusive(True)
        self.stage_rows: list[DpiStageRow] = []
        self._dpi_count = 6

        for i in range(cp.DPI_SLOTS):
            row = DpiStageRow(i, lang=self.lang)
            self.dpi_radio_group.addButton(row.radio, i)
            row.changed.connect(self._update_dirty_state)
            self.stage_rows.append(row)
            stages_lay.addWidget(row)

        stages_lay.addStretch()
        scroll.setWidget(stages_container)
        dpi_lay.addWidget(scroll, stretch=1)

        self.lbl_dpi_hint = QLabel()
        self.lbl_dpi_hint.setObjectName("Muted")
        self.lbl_dpi_hint.setWordWrap(True)
        dpi_lay.addWidget(self.lbl_dpi_hint)

        layout.addWidget(dpi_card, stretch=1)
        return tab

    def _build_sensor_power_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(12)

        # Sensor card
        sensor_card = QFrame()
        sensor_card.setObjectName("Card")
        grid = QGridLayout(sensor_card)
        grid.setContentsMargins(16, 14, 16, 14)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(12)

        self.lbl_sensor_title = QLabel()
        self.lbl_sensor_title.setObjectName("SectionTitle")
        grid.addWidget(self.lbl_sensor_title, 0, 0, 1, 2)

        # LOD
        self.lbl_lod_caption = QLabel()
        grid.addWidget(self.lbl_lod_caption, 1, 0)
        lod_row = QHBoxLayout()
        lod_row.setSpacing(8)
        self.lod_group = QButtonGroup(self)
        self.lod_group.setExclusive(True)
        self.lod_buttons: dict[int, QPushButton] = {}
        self._lod_mm = {3: "0.7", 1: "1.0", 2: "2.0"}
        for hw_val, _title in cp.LOD_OPTIONS:
            btn = QPushButton()
            btn.setObjectName("PillBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.lod_group.addButton(btn, hw_val)
            self.lod_buttons[hw_val] = btn
            lod_row.addWidget(btn)
        lod_row.addStretch()
        self.lod_group.idToggled.connect(self._on_any_widget_changed)
        grid.addLayout(lod_row, 1, 1)

        # Sensor performance mode
        self.lbl_sensor_mode_caption = QLabel()
        grid.addWidget(self.lbl_sensor_mode_caption, 2, 0)
        self.combo_sensor_mode = QComboBox()
        for hw_val, _title in cp.SENSOR_MODE_OPTIONS:
            self.combo_sensor_mode.addItem("", hw_val)
        self.combo_sensor_mode.currentIndexChanged.connect(self._on_any_widget_changed)
        grid.addWidget(self.combo_sensor_mode, 2, 1)

        # Debounce
        self.lbl_debounce_caption = QLabel()
        grid.addWidget(self.lbl_debounce_caption, 3, 0)
        deb_row = QHBoxLayout()
        deb_row.setSpacing(10)
        self.slider_debounce = QSlider(Qt.Orientation.Horizontal)
        self.slider_debounce.setRange(0, 30)
        self.spin_debounce = QSpinBox()
        self.spin_debounce.setRange(0, 30)
        self.spin_debounce.setFixedWidth(88)
        self.slider_debounce.valueChanged.connect(self.spin_debounce.setValue)
        self.spin_debounce.valueChanged.connect(self.slider_debounce.setValue)
        self.spin_debounce.valueChanged.connect(self._on_any_widget_changed)
        deb_row.addWidget(self.slider_debounce, stretch=1)
        deb_row.addWidget(self.spin_debounce)
        grid.addLayout(deb_row, 3, 1)

        # Sensor feature checkboxes
        self.chk_motion_sync = QCheckBox()
        self.chk_motion_sync.toggled.connect(self._on_any_widget_changed)
        grid.addWidget(self.chk_motion_sync, 4, 0, 1, 2)

        self.chk_angle_snap = QCheckBox()
        self.chk_angle_snap.toggled.connect(self._on_any_widget_changed)
        grid.addWidget(self.chk_angle_snap, 5, 0, 1, 2)

        self.chk_ripple = QCheckBox()
        self.chk_ripple.toggled.connect(self._on_any_widget_changed)
        grid.addWidget(self.chk_ripple, 6, 0, 1, 2)

        layout.addWidget(sensor_card)

        # Power / Sleep card
        power_card = QFrame()
        power_card.setObjectName("Card")
        p_lay = QVBoxLayout(power_card)
        p_lay.setContentsMargins(16, 14, 16, 14)
        p_lay.setSpacing(10)

        self.lbl_power_title = QLabel()
        self.lbl_power_title.setObjectName("SectionTitle")
        p_lay.addWidget(self.lbl_power_title)

        sleep_row = QHBoxLayout()
        sleep_row.setSpacing(10)
        self.lbl_sleep_caption = QLabel()
        sleep_row.addWidget(self.lbl_sleep_caption)

        self.spin_sleep = QSpinBox()
        self.spin_sleep.setRange(10, 1800)
        self.spin_sleep.setSingleStep(10)
        self.spin_sleep.setFixedWidth(110)
        self.spin_sleep.valueChanged.connect(self._on_sleep_changed)
        sleep_row.addWidget(self.spin_sleep)

        self.lbl_sleep_human = QLabel()
        self.lbl_sleep_human.setObjectName("Muted")
        sleep_row.addWidget(self.lbl_sleep_human)
        sleep_row.addStretch()
        p_lay.addLayout(sleep_row)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        self.sleep_preset_buttons: list[tuple[int, QPushButton]] = []
        for sec in (30, 60, 180, 300, 600, 1800):
            b = QPushButton()
            b.clicked.connect(lambda _=False, s=sec: self.spin_sleep.setValue(s))
            self.sleep_preset_buttons.append((sec, b))
            preset_row.addWidget(b)
        preset_row.addStretch()
        p_lay.addLayout(preset_row)

        layout.addWidget(power_card)
        layout.addStretch()
        return tab

    def _on_language_changed(self, _index: int) -> None:
        new_lang = self.combo_lang.currentData()
        if new_lang in TRANSLATIONS and new_lang != self.lang:
            self.lang = new_lang
            self.settings.setValue("language", self.lang)
            self._apply_language()

    def _apply_language(self) -> None:
        self.setWindowTitle(self._t("window_title"))
        self.combo_lang.setToolTip(self._t("tip_lang"))

        if self.device_info is not None:
            self._update_header(self.device_info)
        else:
            self.lbl_device_sub.setText(self._t("searching"))

        self.btn_refresh.setText(self._t("btn_refresh"))
        self.btn_refresh.setToolTip(self._t("tip_refresh"))
        self.btn_backup.setText(self._t("btn_backup"))
        self.btn_backup.setToolTip(self._t("tip_backup"))
        self.btn_restore.setText(self._t("btn_restore"))
        self.btn_restore.setToolTip(self._t("tip_restore"))

        self.tabs.setTabText(0, self._t("tab_dpi_poll"))
        self.tabs.setTabText(1, self._t("tab_sensor_power"))

        self.btn_revert.setText(self._t("btn_revert"))
        self.btn_apply.setText(self._t("btn_apply"))

        # Polling rate card
        self.lbl_poll_title.setText(self._t("sec_polling"))
        hz_unit = self._t("hz_unit")
        for hz, btn in self.poll_buttons.items():
            btn.setText(f"{hz // 1000}K {hz_unit}" if hz >= 2000 else f"{hz} {hz_unit}")
        self.lbl_poll_hint.setText(self._t("poll_hint"))

        # DPI card
        self.lbl_dpi_title.setText(self._t("sec_dpi"))
        self.chk_split_xy.setText(self._t("chk_split_xy"))
        self.lbl_stages_caption.setText(self._t("lbl_stages"))
        self.btn_dpi_dec.setToolTip(self._t("tip_dpi_dec"))
        self.btn_dpi_inc.setToolTip(self._t("tip_dpi_inc"))
        self.lbl_dpi_hint.setText(self._t("dpi_hint"))
        for row in self.stage_rows:
            row.set_language(self.lang)

        # Sensor card
        self.lbl_sensor_title.setText(self._t("sec_sensor"))
        self.lbl_lod_caption.setText(self._t("lbl_lod"))
        mm_unit = self._t("mm_unit")
        for hw_val, btn in self.lod_buttons.items():
            btn.setText(f"{self._lod_mm[hw_val]} {mm_unit}")

        self.lbl_sensor_mode_caption.setText(self._t("lbl_sensor_mode"))
        mode_keys = {0: "mode_lp", 1: "mode_hp", 2: "mode_oc"}
        self._loading_ui = True
        try:
            for i in range(self.combo_sensor_mode.count()):
                hw_val = self.combo_sensor_mode.itemData(i)
                if hw_val in mode_keys:
                    self.combo_sensor_mode.setItemText(i, self._t(mode_keys[hw_val]))
        finally:
            self._loading_ui = False

        self.lbl_debounce_caption.setText(self._t("lbl_debounce"))
        self.spin_debounce.setSuffix(self._t("ms_suffix"))
        self.chk_motion_sync.setText(self._t("chk_motion_sync"))
        self.chk_angle_snap.setText(self._t("chk_angle_snap"))
        self.chk_ripple.setText(self._t("chk_ripple"))

        # Power card
        self.lbl_power_title.setText(self._t("sec_power"))
        self.lbl_sleep_caption.setText(self._t("lbl_sleep"))
        self.spin_sleep.setSuffix(self._t("sec_suffix"))
        self._update_sleep_label(self.spin_sleep.value())
        u_s = self._t("unit_s")
        u_m = self._t("unit_min")
        for sec, btn in self.sleep_preset_buttons:
            btn.setText(f"{sec} {u_s}" if sec < 60 else f"{sec // 60} {u_m}")

        if not self._busy:
            if self.base_config is not None:
                self._update_dirty_state()
            else:
                self.lbl_status.setText(self._t("connecting"))

    def _set_busy(self, busy: bool, msg: str = "") -> None:
        self._busy = busy
        self.btn_refresh.setEnabled(not busy)
        self.btn_backup.setEnabled(not busy and self.base_config is not None)
        self.btn_restore.setEnabled(not busy and self.device_info is not None)
        self.tabs.setEnabled(not busy and self.base_config is not None)
        if msg:
            self.lbl_status.setText(msg)
        if busy:
            self.btn_apply.setEnabled(False)
            self.btn_revert.setEnabled(False)
        else:
            self._update_dirty_state()

    def read_from_mouse(self) -> None:
        if self._busy:
            return
        self._set_busy(True, self._t("status_reading"))
        worker = ReadWorker(self.lang, self)
        worker.loaded.connect(self._on_read_loaded)
        worker.failed.connect(self._on_read_failed)
        self._worker = worker
        worker.start()

    def _ensure_initial_backup(self, raw_eeprom: bytes) -> None:
        try:
            os.makedirs(BACKUP_DIR, exist_ok=True)
            initial_path = os.path.join(BACKUP_DIR, "eeprom_initial.bin")
            if not os.path.exists(initial_path) and len(raw_eeprom) == cp.EEPROM_SIZE:
                with open(initial_path, "wb") as f:
                    f.write(raw_eeprom)
        except OSError:
            pass

    def _update_header(self, info: cp.DeviceInfo) -> None:
        self.lbl_device_name.setText(info.product_name)
        fw_part = (
            self._t("firmware_part", fw=info.firmware_version)
            if info.firmware_version
            else ""
        )
        self.lbl_device_sub.setText(f"USB {info.vid_pid}{fw_part} • {info.device_path}")

        if info.battery is not None:
            b = info.battery
            icon = "⚡" if b.charging else "🔋"
            volt = (
                f"{b.voltage_mv / 1000:.2f} {self._t('volt_unit')}"
                if b.voltage_mv > 0
                else ""
            )
            sep = " • " if volt else ""
            self.lbl_battery.setText(f"{icon} {b.percent}%{sep}{volt}")
            color = (
                "#4ade80"
                if (b.charging or b.percent >= 50)
                else ("#facc15" if b.percent >= 20 else "#f87171")
            )
            self.lbl_battery.setStyleSheet(
                f"background-color: #1c242c; border: 1px solid {color}; "
                f"border-radius: 8px; padding: 6px 12px; font-weight: 600; color: {color};"
            )
        else:
            self.lbl_battery.setText("🔋 —")

    def _populate_ui_from_config(self, cfg: cp.MouseConfig) -> None:
        self._loading_ui = True
        try:
            # Polling rate
            if cfg.polling_hz in self.poll_buttons:
                self.poll_buttons[cfg.polling_hz].setChecked(True)

            # DPI stages
            self._dpi_count = max(1, min(cp.DPI_SLOTS, cfg.dpi_count))
            split = any(
                cfg.dpi_stages[i].dpi_x != cfg.dpi_stages[i].dpi_y
                for i in range(self._dpi_count)
            )
            self.chk_split_xy.setChecked(split)
            for i, row in enumerate(self.stage_rows):
                row.set_split_xy(split)
                row.set_stage(cfg.dpi_stages[i], active=(i == cfg.dpi_active))
                row.setVisible(i < self._dpi_count)
            self._refresh_dpi_count_controls()

            # LOD
            if cfg.lod in self.lod_buttons:
                self.lod_buttons[cfg.lod].setChecked(True)

            # Sensor mode
            idx = self.combo_sensor_mode.findData(cfg.sensor_mode)
            if idx >= 0:
                self.combo_sensor_mode.setCurrentIndex(idx)

            # Debounce
            self.spin_debounce.setValue(cfg.debounce_ms)
            self.slider_debounce.setValue(cfg.debounce_ms)

            # Flags
            self.chk_motion_sync.setChecked(cfg.motion_sync)
            self.chk_angle_snap.setChecked(cfg.angle_snap)
            self.chk_ripple.setChecked(cfg.ripple)

            # Sleep
            self.spin_sleep.setValue(max(10, min(1800, cfg.sleep_seconds)))
            self._update_sleep_label(self.spin_sleep.value())
        finally:
            self._loading_ui = False

    def _collect_config_from_ui(self) -> cp.MouseConfig:
        assert self.base_config is not None
        cfg = copy.deepcopy(self.base_config)

        checked_poll = self.poll_group.checkedId()
        if checked_poll > 0:
            cfg.polling_hz = checked_poll

        cfg.dpi_count = self._dpi_count
        checked_dpi = self.dpi_radio_group.checkedId()
        cfg.dpi_active = max(0, min(self._dpi_count - 1, checked_dpi if checked_dpi >= 0 else 0))

        cfg.dpi_stages = [row.get_stage() for row in self.stage_rows]

        checked_lod = self.lod_group.checkedId()
        if checked_lod in (1, 2, 3):
            cfg.lod = checked_lod

        cfg.sensor_mode = int(self.combo_sensor_mode.currentData() or 0)
        cfg.debounce_ms = int(self.spin_debounce.value())
        cfg.motion_sync = self.chk_motion_sync.isChecked()
        cfg.angle_snap = self.chk_angle_snap.isChecked()
        cfg.ripple = self.chk_ripple.isChecked()
        cfg.sleep_seconds = max(10, round(self.spin_sleep.value() / 10) * 10)
        return cfg

    def _on_read_loaded(self, info: cp.DeviceInfo, cfg: cp.MouseConfig) -> None:
        self.device_info = info
        self.base_config = cfg
        self._ensure_initial_backup(cfg.raw_eeprom)
        self._update_header(info)
        self._populate_ui_from_config(cfg)
        self._set_busy(False, self._t("status_read_ok"))

    def _on_read_failed(self, err: str) -> None:
        self._set_busy(False, self._t("status_read_err", err=err))
        QMessageBox.warning(self, self._t("dlg_read_err_title"), err)

    def _on_poll_toggled(self, _id: int, checked: bool) -> None:
        if checked and not self._loading_ui:
            self._update_dirty_state()

    def _on_any_widget_changed(self, *_args) -> None:
        if not self._loading_ui:
            self._update_dirty_state()

    def _on_sleep_changed(self, val: int) -> None:
        self._update_sleep_label(val)
        if not self._loading_ui:
            self._update_dirty_state()

    def _update_sleep_label(self, sec: int) -> None:
        u_s = self._t("unit_s")
        u_m = self._t("unit_min")
        if sec < 60:
            self.lbl_sleep_human.setText(f"({sec} {u_s})")
        elif sec % 60 == 0:
            self.lbl_sleep_human.setText(f"({sec // 60} {u_m})")
        else:
            self.lbl_sleep_human.setText(f"({sec // 60} {u_m} {sec % 60} {u_s})")

    def _on_split_xy_toggled(self, checked: bool) -> None:
        for row in self.stage_rows:
            row.set_split_xy(checked)
        if not self._loading_ui:
            self._update_dirty_state()

    def _change_dpi_count(self, delta: int) -> None:
        new_count = max(1, min(cp.DPI_SLOTS, self._dpi_count + delta))
        if new_count == self._dpi_count:
            return
        self._dpi_count = new_count
        for i, row in enumerate(self.stage_rows):
            row.setVisible(i < self._dpi_count)
        if self.dpi_radio_group.checkedId() >= self._dpi_count:
            self.stage_rows[self._dpi_count - 1].radio.setChecked(True)
        self._refresh_dpi_count_controls()
        self._update_dirty_state()

    def _refresh_dpi_count_controls(self) -> None:
        self.lbl_dpi_count.setText(str(self._dpi_count))
        self.btn_dpi_dec.setEnabled(self._dpi_count > 1)
        self.btn_dpi_inc.setEnabled(self._dpi_count < cp.DPI_SLOTS)

    def _update_dirty_state(self) -> None:
        if self._busy or self.base_config is None:
            self.btn_apply.setEnabled(False)
            self.btn_revert.setEnabled(False)
            return

        current = self._collect_config_from_ui()
        diff = current.diff_records(self.base_config.raw_eeprom)
        if not diff:
            self.btn_apply.setEnabled(False)
            self.btn_revert.setEnabled(False)
            self.lbl_status.setText(self._t("status_synced"))
            self.lbl_status.setStyleSheet("color: #4ade80; font-size: 12px;")
        else:
            self.btn_apply.setEnabled(True)
            self.btn_revert.setEnabled(True)
            names = ", ".join(
                localize_record_label(self.lang, addr, lbl) for addr, _d, lbl in diff[:3]
            )
            if len(diff) > 3:
                names += self._t("status_more", n=len(diff) - 3)
            self.lbl_status.setText(self._t("status_dirty", count=len(diff), names=names))
            self.lbl_status.setStyleSheet("color: #facc15; font-size: 12px;")

    def revert_changes(self) -> None:
        if self.base_config is not None:
            self._populate_ui_from_config(self.base_config)
            self._update_dirty_state()

    def apply_to_mouse(self) -> None:
        if self._busy or self.base_config is None or self.device_info is None:
            return
        current = self._collect_config_from_ui()
        diff = current.diff_records(self.base_config.raw_eeprom)
        if not diff:
            return

        self._set_busy(True, self._t("status_writing", count=len(diff)))
        worker = WriteWorker(self.device_info.device_path, diff, self.device_info, self.lang, self)
        worker.done.connect(self._on_write_done)
        worker.failed.connect(self._on_write_failed)
        self._worker = worker
        worker.start()

    def _on_write_done(self, info: cp.DeviceInfo, cfg: cp.MouseConfig, written_count: int) -> None:
        self.device_info = info
        self.base_config = cfg
        self._update_header(info)
        self._populate_ui_from_config(cfg)
        self._set_busy(False)
        self.lbl_status.setText(self._t("status_written", count=written_count))
        self.lbl_status.setStyleSheet("color: #4ade80; font-size: 12px;")

    def _on_write_failed(self, err: str) -> None:
        self._set_busy(False)
        self.lbl_status.setText(self._t("status_write_err", err=err))
        self.lbl_status.setStyleSheet("color: #f87171; font-size: 12px;")
        QMessageBox.critical(self, self._t("dlg_write_err_title"), err)

    def save_backup(self) -> None:
        if self.base_config is None or not self.base_config.raw_eeprom:
            return
        os.makedirs(BACKUP_DIR, exist_ok=True)
        default_name = os.path.join(
            BACKUP_DIR, f"eeprom_{time.strftime('%Y%m%d_%H%M%S')}.bin"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, self._t("dlg_save_backup"), default_name, self._t("dlg_file_filter")
        )
        if not path:
            return
        try:
            with open(path, "wb") as f:
                f.write(self.base_config.raw_eeprom)
            self.lbl_status.setText(self._t("status_backup_ok", name=os.path.basename(path)))
            self.lbl_status.setStyleSheet("color: #4ade80; font-size: 12px;")
        except OSError as exc:
            QMessageBox.critical(self, self._t("dlg_save_err"), str(exc))

    def restore_backup(self) -> None:
        if self._busy or self.device_info is None or self.base_config is None:
            return
        os.makedirs(BACKUP_DIR, exist_ok=True)
        path, _ = QFileDialog.getOpenFileName(
            self, self._t("dlg_open_backup"), BACKUP_DIR, self._t("dlg_file_filter")
        )
        if not path:
            return
        try:
            with open(path, "rb") as f:
                mem = f.read()
        except OSError as exc:
            QMessageBox.critical(self, self._t("dlg_file_read_err"), str(exc))
            return

        if len(mem) < cp.EEPROM_SIZE:
            QMessageBox.warning(
                self,
                self._t("dlg_invalid_file"),
                self._t("dlg_invalid_size", got=len(mem), need=cp.EEPROM_SIZE),
            )
            return

        restored_cfg = cp.MouseConfig.from_eeprom(mem)
        diff = restored_cfg.diff_records(self.base_config.raw_eeprom)
        if not diff:
            QMessageBox.information(
                self, self._t("dlg_restore_title"), self._t("dlg_restore_same")
            )
            return

        ans = QMessageBox.question(
            self,
            self._t("dlg_restore_confirm_title"),
            self._t("dlg_restore_confirm_body", name=os.path.basename(path), count=len(diff)),
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        self._set_busy(True, self._t("status_restoring"))
        worker = WriteWorker(self.device_info.device_path, diff, self.device_info, self.lang, self)
        worker.done.connect(self._on_write_done)
        worker.failed.connect(self._on_write_failed)
        self._worker = worker
        worker.start()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("attack-shark-config")
    app.setStyleSheet(DARK_STYLE)

    signal.signal(signal.SIGINT, lambda *_: app.quit())
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    sig_timer = QTimer()
    sig_timer.start(500)
    sig_timer.timeout.connect(lambda: None)

    win = AttackSharkConfigWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

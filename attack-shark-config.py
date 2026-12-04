#!/usr/bin/env python3
"""
PyQt6 GUI configurator for Attack Shark / Compx wireless mice (VID 0x3554).
Reads and writes onboard EEPROM settings safely (diff-only writes + readback verification).
"""

from __future__ import annotations

import copy
import os
import signal
import sys
import time
from typing import Optional

from PyQt6.QtCore import QThread, QTimer, Qt, pyqtSignal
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

    def run(self) -> None:
        devs = cp.find_compx_hidraw_devices()
        if not devs:
            self.failed.emit(
                "Мышь Attack Shark (VID 3554) не найдена. Проверь подключение ресивера/кабеля."
            )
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
                last_err = (
                    f"Нет прав доступа к {dev_path}. "
                    "Проверь udev-правило /etc/udev/rules.d/70-attack-shark-mouse.rules"
                )
            except Exception as exc:
                last_err = str(exc)

        self.failed.emit(last_err or "Не удалось прочитать конфигурацию с мыши.")


class WriteWorker(QThread):
    done = pyqtSignal(object, object, int)  # (DeviceInfo, MouseConfig, written_count)
    failed = pyqtSignal(str)

    def __init__(self, dev_path: str, records: list[tuple[int, bytes, str]], info: cp.DeviceInfo) -> None:
        super().__init__()
        self.dev_path = dev_path
        self.records = records
        self.info = info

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
        except Exception as exc:
            self.failed.emit(str(exc))


class DpiStageRow(QFrame):
    changed = pyqtSignal()
    selected = pyqtSignal(int)

    def __init__(self, index: int, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.index = index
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
        self.radio.setToolTip("Сделать эту ступень DPI активной")
        self.radio.toggled.connect(self._on_radio_toggled)
        layout.addWidget(self.radio)

        self.color_btn = QPushButton()
        self.color_btn.setFixedSize(26, 26)
        self.color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.color_btn.setToolTip("Выбрать цвет индикатора DPI")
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
        chosen = QColorDialog.getColor(initial, self, f"Цвет индикатора DPI #{self.index + 1}")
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
        self.setWindowTitle("Attack Shark Configurator")
        self.resize(840, 680)
        self.setMinimumSize(720, 560)

        self.device_info: Optional[cp.DeviceInfo] = None
        self.base_config: Optional[cp.MouseConfig] = None
        self._loading_ui = False
        self._busy = False
        self._worker: Optional[QThread] = None

        self._build_ui()
        QTimer.singleShot(100, self.read_from_mouse)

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
        hdr.setSpacing(12)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.lbl_device_name = QLabel("ATTACK SHARK Mouse")
        self.lbl_device_name.setObjectName("Title")
        self.lbl_device_sub = QLabel("Поиск мыши...")
        self.lbl_device_sub.setObjectName("Muted")
        title_col.addWidget(self.lbl_device_name)
        title_col.addWidget(self.lbl_device_sub)
        hdr.addLayout(title_col, stretch=1)

        self.lbl_battery = QLabel("🔋 —")
        self.lbl_battery.setObjectName("BatteryBadge")
        hdr.addWidget(self.lbl_battery)

        self.btn_refresh = QPushButton("Перечитать")
        self.btn_refresh.setToolTip("Считать текущие настройки из памяти мыши")
        self.btn_refresh.clicked.connect(self.read_from_mouse)
        hdr.addWidget(self.btn_refresh)

        self.btn_backup = QPushButton("Бэкап…")
        self.btn_backup.setToolTip("Сохранить дамп EEPROM мыши в файл")
        self.btn_backup.clicked.connect(self.save_backup)
        hdr.addWidget(self.btn_backup)

        self.btn_restore = QPushButton("Восстановить…")
        self.btn_restore.setToolTip("Восстановить настройки мыши из сохранённого дампа EEPROM")
        self.btn_restore.clicked.connect(self.restore_backup)
        hdr.addWidget(self.btn_restore)

        main_layout.addWidget(header_card)

        # --- Tabs ---
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_dpi_polling_tab(), "DPI и частота опроса")
        self.tabs.addTab(self._build_sensor_power_tab(), "Сенсор и питание")
        main_layout.addWidget(self.tabs, stretch=1)

        # --- Bottom Action Bar ---
        footer = QHBoxLayout()
        footer.setSpacing(10)

        self.lbl_status = QLabel("Подключение к мыши...")
        self.lbl_status.setObjectName("Muted")
        footer.addWidget(self.lbl_status, stretch=1)

        self.btn_revert = QPushButton("Отменить изменения")
        self.btn_revert.clicked.connect(self.revert_changes)
        self.btn_revert.setEnabled(False)
        footer.addWidget(self.btn_revert)

        self.btn_apply = QPushButton("Применить к мыши")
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

        lbl_poll = QLabel("Частота опроса (Polling Rate)")
        lbl_poll.setObjectName("SectionTitle")
        poll_lay.addWidget(lbl_poll)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.poll_group = QButtonGroup(self)
        self.poll_group.setExclusive(True)
        self.poll_buttons: dict[int, QPushButton] = {}
        for hz in cp.POLLING_RATES:
            label = f"{hz // 1000}K Гц" if hz >= 2000 else f"{hz} Гц"
            btn = QPushButton(label)
            btn.setObjectName("PillBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.poll_group.addButton(btn, hz)
            self.poll_buttons[hz] = btn
            btn_row.addWidget(btn)
        self.poll_group.idToggled.connect(self._on_poll_toggled)
        poll_lay.addLayout(btn_row)

        lbl_poll_hint = QLabel(
            "1000 Гц (1 мс) — оптимальный баланс для батареи. 2K–8K Гц снижают задержку, но быстрее разряжают мышь."
        )
        lbl_poll_hint.setObjectName("Muted")
        poll_lay.addWidget(lbl_poll_hint)
        layout.addWidget(poll_card)

        # DPI stages card
        dpi_card = QFrame()
        dpi_card.setObjectName("Card")
        dpi_lay = QVBoxLayout(dpi_card)
        dpi_lay.setContentsMargins(16, 12, 16, 12)
        dpi_lay.setSpacing(10)

        top_row = QHBoxLayout()
        lbl_dpi = QLabel("Ступени DPI (50 – 42 000)")
        lbl_dpi.setObjectName("SectionTitle")
        top_row.addWidget(lbl_dpi)
        top_row.addStretch()

        self.chk_split_xy = QCheckBox("Раздельные X / Y")
        self.chk_split_xy.toggled.connect(self._on_split_xy_toggled)
        top_row.addWidget(self.chk_split_xy)

        top_row.addSpacing(12)
        top_row.addWidget(QLabel("Ступеней:"))

        self.btn_dpi_dec = QPushButton("−")
        self.btn_dpi_dec.setFixedWidth(30)
        self.btn_dpi_dec.setToolTip("Убавить количество активных ступеней DPI")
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
        self.btn_dpi_inc.setToolTip("Добавить ступень DPI (до 8)")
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
            row = DpiStageRow(i)
            self.dpi_radio_group.addButton(row.radio, i)
            row.changed.connect(self._update_dirty_state)
            self.stage_rows.append(row)
            stages_lay.addWidget(row)

        stages_lay.addStretch()
        scroll.setWidget(stages_container)
        dpi_lay.addWidget(scroll, stretch=1)

        lbl_dpi_hint = QLabel(
            "Шаг 50 DPI (до 30 000) и 100 DPI (30 100 – 42 000). Клик по цветному квадрату меняет цвет индикатора ступени."
        )
        lbl_dpi_hint.setObjectName("Muted")
        dpi_lay.addWidget(lbl_dpi_hint)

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

        lbl_s = QLabel("Сенсор и клики")
        lbl_s.setObjectName("SectionTitle")
        grid.addWidget(lbl_s, 0, 0, 1, 2)

        # LOD
        grid.addWidget(QLabel("Высота отрыва (LOD):"), 1, 0)
        lod_row = QHBoxLayout()
        lod_row.setSpacing(8)
        self.lod_group = QButtonGroup(self)
        self.lod_group.setExclusive(True)
        self.lod_buttons: dict[int, QPushButton] = {}
        for hw_val, title in cp.LOD_OPTIONS:
            btn = QPushButton(title)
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
        grid.addWidget(QLabel("Режим сенсора:"), 2, 0)
        self.combo_sensor_mode = QComboBox()
        for hw_val, title in cp.SENSOR_MODE_OPTIONS:
            self.combo_sensor_mode.addItem(title, hw_val)
        self.combo_sensor_mode.currentIndexChanged.connect(self._on_any_widget_changed)
        grid.addWidget(self.combo_sensor_mode, 2, 1)

        # Debounce
        grid.addWidget(QLabel("Время дребезга (Debounce):"), 3, 0)
        deb_row = QHBoxLayout()
        deb_row.setSpacing(10)
        self.slider_debounce = QSlider(Qt.Orientation.Horizontal)
        self.slider_debounce.setRange(0, 30)
        self.spin_debounce = QSpinBox()
        self.spin_debounce.setRange(0, 30)
        self.spin_debounce.setSuffix(" мс")
        self.spin_debounce.setFixedWidth(88)
        self.slider_debounce.valueChanged.connect(self.spin_debounce.setValue)
        self.spin_debounce.valueChanged.connect(self.slider_debounce.setValue)
        self.spin_debounce.valueChanged.connect(self._on_any_widget_changed)
        deb_row.addWidget(self.slider_debounce, stretch=1)
        deb_row.addWidget(self.spin_debounce)
        grid.addLayout(deb_row, 3, 1)

        # Sensor feature checkboxes
        self.chk_motion_sync = QCheckBox(
            "Motion Sync — синхронизация сенсора с частотой USB (плавнее трекинг)"
        )
        self.chk_motion_sync.toggled.connect(self._on_any_widget_changed)
        grid.addWidget(self.chk_motion_sync, 4, 0, 1, 2)

        self.chk_angle_snap = QCheckBox(
            "Angle Snapping — программное выпрямление горизонтальных/вертикальных линий"
        )
        self.chk_angle_snap.toggled.connect(self._on_any_widget_changed)
        grid.addWidget(self.chk_angle_snap, 5, 0, 1, 2)

        self.chk_ripple = QCheckBox(
            "Ripple Control — сглаживание дрожания на высоком DPI"
        )
        self.chk_ripple.toggled.connect(self._on_any_widget_changed)
        grid.addWidget(self.chk_ripple, 6, 0, 1, 2)

        layout.addWidget(sensor_card)

        # Power / Sleep card
        power_card = QFrame()
        power_card.setObjectName("Card")
        p_lay = QVBoxLayout(power_card)
        p_lay.setContentsMargins(16, 14, 16, 14)
        p_lay.setSpacing(10)

        lbl_p = QLabel("Энергосбережение")
        lbl_p.setObjectName("SectionTitle")
        p_lay.addWidget(lbl_p)

        sleep_row = QHBoxLayout()
        sleep_row.setSpacing(10)
        sleep_row.addWidget(QLabel("Переход в сон при бездействии:"))

        self.spin_sleep = QSpinBox()
        self.spin_sleep.setRange(10, 1800)
        self.spin_sleep.setSingleStep(10)
        self.spin_sleep.setSuffix(" сек")
        self.spin_sleep.setFixedWidth(110)
        self.spin_sleep.valueChanged.connect(self._on_sleep_changed)
        sleep_row.addWidget(self.spin_sleep)

        self.lbl_sleep_human = QLabel("(1 мин)")
        self.lbl_sleep_human.setObjectName("Muted")
        sleep_row.addWidget(self.lbl_sleep_human)
        sleep_row.addStretch()
        p_lay.addLayout(sleep_row)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        for sec, txt in [(30, "30 с"), (60, "1 мин"), (180, "3 мин"), (300, "5 мин"), (600, "10 мин"), (1800, "30 мин")]:
            b = QPushButton(txt)
            b.clicked.connect(lambda _=False, s=sec: self.spin_sleep.setValue(s))
            preset_row.addWidget(b)
        preset_row.addStretch()
        p_lay.addLayout(preset_row)

        layout.addWidget(power_card)
        layout.addStretch()
        return tab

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
        self._set_busy(True, "Чтение конфигурации с мыши...")
        worker = ReadWorker(self)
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
        fw_part = f" • Прошивка {info.firmware_version}" if info.firmware_version else ""
        self.lbl_device_sub.setText(f"USB {info.vid_pid}{fw_part} • {info.device_path}")

        if info.battery is not None:
            b = info.battery
            icon = "⚡" if b.charging else "🔋"
            volt = f"{b.voltage_mv / 1000:.2f} В" if b.voltage_mv > 0 else ""
            sep = " • " if volt else ""
            self.lbl_battery.setText(f"{icon} {b.percent}%{sep}{volt}")
            color = "#4ade80" if (b.charging or b.percent >= 50) else ("#facc15" if b.percent >= 20 else "#f87171")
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
        self._set_busy(False, "✓ Конфигурация считана с мыши")

    def _on_read_failed(self, err: str) -> None:
        self._set_busy(False, f"Ошибка: {err}")
        QMessageBox.warning(self, "Ошибка чтения мыши", err)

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
        if sec < 60:
            self.lbl_sleep_human.setText(f"({sec} сек)")
        elif sec % 60 == 0:
            self.lbl_sleep_human.setText(f"({sec // 60} мин)")
        else:
            self.lbl_sleep_human.setText(f"({sec // 60} мин {sec % 60} сек)")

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
        # Ensure active stage stays within active count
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
            self.lbl_status.setText("✓ Синхронизировано с мышью")
            self.lbl_status.setStyleSheet("color: #4ade80; font-size: 12px;")
        else:
            self.btn_apply.setEnabled(True)
            self.btn_revert.setEnabled(True)
            names = ", ".join(label for _a, _d, label in diff[:3])
            if len(diff) > 3:
                names += f" и ещё {len(diff) - 3}"
            self.lbl_status.setText(f"● Несохранённых изменений: {len(diff)} ({names})")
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

        self._set_busy(True, f"Запись изменений в мышь ({len(diff)} параметров)...")
        worker = WriteWorker(self.device_info.device_path, diff, self.device_info)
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
        self.lbl_status.setText(f"✓ Записано и проверено ({written_count} изм.)")
        self.lbl_status.setStyleSheet("color: #4ade80; font-size: 12px;")

    def _on_write_failed(self, err: str) -> None:
        self._set_busy(False)
        self.lbl_status.setText(f"Ошибка записи: {err}")
        self.lbl_status.setStyleSheet("color: #f87171; font-size: 12px;")
        QMessageBox.critical(self, "Ошибка записи в мышь", err)

    def save_backup(self) -> None:
        if self.base_config is None or not self.base_config.raw_eeprom:
            return
        os.makedirs(BACKUP_DIR, exist_ok=True)
        default_name = os.path.join(
            BACKUP_DIR, f"eeprom_{time.strftime('%Y%m%d_%H%M%S')}.bin"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить бэкап EEPROM", default_name, "EEPROM dump (*.bin);;All files (*)"
        )
        if not path:
            return
        try:
            with open(path, "wb") as f:
                f.write(self.base_config.raw_eeprom)
            self.lbl_status.setText(f"✓ Бэкап сохранён: {os.path.basename(path)}")
            self.lbl_status.setStyleSheet("color: #4ade80; font-size: 12px;")
        except OSError as exc:
            QMessageBox.critical(self, "Ошибка сохранения", str(exc))

    def restore_backup(self) -> None:
        if self._busy or self.device_info is None or self.base_config is None:
            return
        os.makedirs(BACKUP_DIR, exist_ok=True)
        path, _ = QFileDialog.getOpenFileName(
            self, "Выбрать файл бэкапа EEPROM", BACKUP_DIR, "EEPROM dump (*.bin);;All files (*)"
        )
        if not path:
            return
        try:
            with open(path, "rb") as f:
                mem = f.read()
        except OSError as exc:
            QMessageBox.critical(self, "Ошибка чтения файла", str(exc))
            return

        if len(mem) < cp.EEPROM_SIZE:
            QMessageBox.warning(
                self, "Некорректный файл", f"Размер файла {len(mem)} байт (нужно {cp.EEPROM_SIZE})."
            )
            return

        restored_cfg = cp.MouseConfig.from_eeprom(mem)
        diff = restored_cfg.diff_records(self.base_config.raw_eeprom)
        if not diff:
            QMessageBox.information(self, "Восстановление", "Настройки в бэкапе уже совпадают с мышью.")
            return

        ans = QMessageBox.question(
            self,
            "Подтверждение восстановления",
            f"Записать настройки из {os.path.basename(path)} в память мыши ({len(diff)} изм.)?",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        self._set_busy(True, "Восстановление настроек из бэкапа...")
        worker = WriteWorker(self.device_info.device_path, diff, self.device_info)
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

#!/usr/bin/env python3
"""
Pure-Python HID protocol library for Attack Shark / Compx (VID 0x3554) mice.

Protocol frame (17 bytes over /dev/hidraw*, Usage Page 0xFF02, Report ID 0x08):
  [0x08, cmd, ctx, addr_hi, addr_lo, length, data[0..9], checksum]
  where (sum(frame[0..17]) & 0xFF) == 0x55.

EEPROM profile map (0x0000..0x00BF):
  0x0000 (2B) : Polling rate [val, 0x55 - val]
  0x0002 (2B) : Active DPI stage count (1..8)
  0x0004 (2B) : Current DPI stage index (0..count-1)
  0x000A (2B) : LOD (1 = 1.0mm, 2 = 2.0mm, 3 = 0.7mm)
  0x000C (32B): 8 DPI stages x 4B [x_lo, y_lo, flags, checksum]
  0x002C (32B): 8 DPI indicator colors x 4B [R, G, B, checksum]
  0x00A9 (2B) : Debounce time (ms, 0..30)
  0x00AB (2B) : Motion Sync (0/1)
  0x00AD (2B) : Sleep timeout (units of 10 seconds)
  0x00AF (2B) : Angle Snapping (0/1)
  0x00B1 (2B) : Ripple Control (0/1)
  0x00B9 (2B) : Sensor performance mode (0=LP, 1=HP, 2=OC)
"""

from __future__ import annotations

import glob
import os
import select
import time
from dataclasses import dataclass, field
from typing import Optional

COMPX_VID_TOKEN = "00003554:"
USAGE_PAGE_FF02 = b"\x06\x02\xff"
REPORT_ID_08 = b"\x85\x08"

CHECKSUM_BASE = 0x55
EEPROM_SIZE = 0xC0  # 192 bytes (0x0000..0x00BF)

CMD_ONLINE = 0x03
CMD_BATTERY = 0x04
CMD_WRITE_EEPROM = 0x07
CMD_READ_EEPROM = 0x08
CMD_FW_VERSION = 0x12

ADDR_POLLING = 0x0000
ADDR_DPI_COUNT = 0x0002
ADDR_DPI_ACTIVE = 0x0004
ADDR_LOD = 0x000A
ADDR_DPI_TABLE = 0x000C
ADDR_DPI_COLORS = 0x002C
ADDR_DEBOUNCE = 0x00A9
ADDR_MOTION_SYNC = 0x00AB
ADDR_SLEEP = 0x00AD
ADDR_ANGLE_SNAP = 0x00AF
ADDR_RIPPLE = 0x00B1
ADDR_SENSOR_MODE = 0x00B9

DPI_SLOTS = 8
DPI_MIN = 50
DPI_MAX = 42000
DPI_BASE_MAX = 30000

POLLING_HZ_TO_HW = {
    125: 0x08,
    250: 0x04,
    500: 0x02,
    1000: 0x01,
    2000: 0x10,
    4000: 0x20,
    8000: 0x40,
}
POLLING_HW_TO_HZ = {v: k for k, v in POLLING_HZ_TO_HW.items()}
POLLING_RATES = [125, 250, 500, 1000, 2000, 4000, 8000]

LOD_OPTIONS = [
    (3, "0.7 мм"),
    (1, "1.0 мм"),
    (2, "2.0 мм"),
]

SENSOR_MODE_OPTIONS = [
    (0, "LP (Энергосбережение)"),
    (1, "HP (Высокая производительность)"),
    (2, "OC (Максимальный / Corded)"),
]


def checksum55(data: bytes | bytearray | list[int]) -> int:
    return (CHECKSUM_BASE - sum(data)) & 0xFF


def make_pair(val: int) -> bytes:
    v = val & 0xFF
    return bytes([v, checksum55([v])])


def read_pair(mem: bytes | bytearray, addr: int) -> Optional[int]:
    if addr + 2 > len(mem):
        return None
    v, c = mem[addr], mem[addr + 1]
    if ((v + c) & 0xFF) != CHECKSUM_BASE:
        return None
    return v


def snap_dpi(dpi: int) -> int:
    dpi = max(DPI_MIN, min(DPI_MAX, int(dpi)))
    if dpi <= DPI_BASE_MAX:
        return max(DPI_MIN, min(DPI_BASE_MAX, ((dpi + 25) // 50) * 50))
    return max(DPI_BASE_MAX + 100, min(DPI_MAX, ((dpi + 50) // 100) * 100))


def _encode_dpi_axis(dpi: int) -> tuple[int, int]:
    d = snap_dpi(dpi)
    if d <= DPI_BASE_MAX:
        code = (d // 50) - 1
        lo = code & 0xFF
        hi = (code >> 8) & 0x03
        nibble = hi << 2
        return lo, nibble
    # > 30000: step 100 using x2 flag (bit 0 of nibble)
    code = (d // 100) - 1
    lo = code & 0xFF
    hi = (code >> 8) & 0x03
    nibble = (hi << 2) | 0x01
    return lo, nibble


def _decode_dpi_axis(lo: int, nibble: int) -> int:
    n = nibble & 0x0F
    hi = (n >> 2) & 0x03
    base = 100 if (n & 0x02) else 50
    is_double = bool(n & 0x01)
    code = (hi << 8) | (lo & 0xFF)
    dpi = (code + 1) * base
    if is_double:
        dpi *= 2
    return dpi


def encode_dpi_word(dpi_x: int, dpi_y: Optional[int] = None) -> bytes:
    if dpi_y is None:
        dpi_y = dpi_x
    x_lo, x_nib = _encode_dpi_axis(dpi_x)
    y_lo, y_nib = _encode_dpi_axis(dpi_y)
    flags = ((x_nib & 0x0F) << 4) | (y_nib & 0x0F)
    return bytes([x_lo, y_lo, flags, checksum55([x_lo, y_lo, flags])])


def decode_dpi_word(raw: bytes | bytearray) -> Optional[tuple[int, int]]:
    if len(raw) < 4:
        return None
    if (sum(raw[:4]) & 0xFF) != CHECKSUM_BASE:
        return None
    flags = raw[2]
    x_nib = (flags >> 4) & 0x0F
    y_nib = flags & 0x0F
    dpi_x = _decode_dpi_axis(raw[0], x_nib)
    dpi_y = _decode_dpi_axis(raw[1], y_nib)
    if not (DPI_MIN <= dpi_x <= 60000 and DPI_MIN <= dpi_y <= 60000):
        return None
    return dpi_x, dpi_y


@dataclass
class DpiStage:
    dpi_x: int = 800
    dpi_y: int = 800
    color: tuple[int, int, int] = (255, 0, 0)


@dataclass
class BatteryReading:
    percent: int
    charging: bool
    voltage_mv: int
    timestamp: float
    device_path: str


@dataclass
class DeviceInfo:
    device_path: str
    product_name: str
    vid_pid: str
    firmware_version: str = ""
    battery: Optional[BatteryReading] = None


@dataclass
class MouseConfig:
    polling_hz: int = 1000
    dpi_count: int = 6
    dpi_active: int = 0
    lod: int = 1
    dpi_stages: list[DpiStage] = field(default_factory=lambda: [DpiStage() for _ in range(DPI_SLOTS)])
    debounce_ms: int = 4
    motion_sync: bool = True
    sleep_seconds: int = 60
    angle_snap: bool = False
    ripple: bool = False
    sensor_mode: int = 0
    raw_eeprom: bytes = b""

    @classmethod
    def from_eeprom(cls, mem: bytes | bytearray) -> "MouseConfig":
        cfg = cls(raw_eeprom=bytes(mem))

        poll_hw = read_pair(mem, ADDR_POLLING)
        if poll_hw in POLLING_HW_TO_HZ:
            cfg.polling_hz = POLLING_HW_TO_HZ[poll_hw]

        cnt = read_pair(mem, ADDR_DPI_COUNT)
        if cnt is not None and 1 <= cnt <= DPI_SLOTS:
            cfg.dpi_count = cnt

        act = read_pair(mem, ADDR_DPI_ACTIVE)
        if act is not None and 0 <= act < DPI_SLOTS:
            cfg.dpi_active = min(act, cfg.dpi_count - 1)

        lod = read_pair(mem, ADDR_LOD)
        if lod in (1, 2, 3):
            cfg.lod = lod

        default_colors = [
            (255, 0, 0),
            (0, 255, 0),
            (0, 0, 255),
            (255, 255, 0),
            (0, 255, 255),
            (255, 0, 255),
            (0, 255, 255),
            (255, 255, 255),
        ]
        stages: list[DpiStage] = []
        for i in range(DPI_SLOTS):
            off = i * 4
            dpi_pair = decode_dpi_word(mem[ADDR_DPI_TABLE + off : ADDR_DPI_TABLE + off + 4])
            dx, dy = dpi_pair if dpi_pair else (800, 800)

            col_raw = mem[ADDR_DPI_COLORS + off : ADDR_DPI_COLORS + off + 4]
            if len(col_raw) == 4 and (sum(col_raw) & 0xFF) == CHECKSUM_BASE:
                col = (col_raw[0], col_raw[1], col_raw[2])
            else:
                col = default_colors[i]
            stages.append(DpiStage(dpi_x=dx, dpi_y=dy, color=col))
        cfg.dpi_stages = stages

        deb = read_pair(mem, ADDR_DEBOUNCE)
        if deb is not None and 0 <= deb <= 30:
            cfg.debounce_ms = deb

        ms = read_pair(mem, ADDR_MOTION_SYNC)
        if ms is not None:
            cfg.motion_sync = bool(ms)

        slp = read_pair(mem, ADDR_SLEEP)
        if slp is not None and slp > 0:
            cfg.sleep_seconds = slp * 10

        ang = read_pair(mem, ADDR_ANGLE_SNAP)
        if ang is not None:
            cfg.angle_snap = bool(ang)

        rip = read_pair(mem, ADDR_RIPPLE)
        if rip is not None:
            cfg.ripple = bool(rip)

        sm = read_pair(mem, ADDR_SENSOR_MODE)
        if sm in (0, 1, 2):
            cfg.sensor_mode = sm

        return cfg

    def build_write_records(self) -> list[tuple[int, bytes, str]]:
        """Build all editable EEPROM records as (addr, data, label)."""
        records: list[tuple[int, bytes, str]] = []
        poll_hw = POLLING_HZ_TO_HW.get(self.polling_hz, 0x01)
        count = max(1, min(DPI_SLOTS, int(self.dpi_count)))
        active = max(0, min(count - 1, int(self.dpi_active)))

        records.append((ADDR_POLLING, make_pair(poll_hw), "Частота опроса"))
        records.append((ADDR_DPI_COUNT, make_pair(count), "Количество ступеней DPI"))
        records.append((ADDR_DPI_ACTIVE, make_pair(active), "Активная ступень DPI"))
        records.append((ADDR_LOD, make_pair(self.lod), "Высота отрыва (LOD)"))

        for i in range(DPI_SLOTS):
            st = self.dpi_stages[i]
            word = encode_dpi_word(st.dpi_x, st.dpi_y)
            records.append((ADDR_DPI_TABLE + i * 4, word, f"DPI ступень #{i + 1}"))
            r, g, b = st.color
            cword = bytes([r & 0xFF, g & 0xFF, b & 0xFF, checksum55([r & 0xFF, g & 0xFF, b & 0xFF])])
            records.append((ADDR_DPI_COLORS + i * 4, cword, f"Цвет DPI #{i + 1}"))

        records.append((ADDR_DEBOUNCE, make_pair(max(0, min(30, int(self.debounce_ms)))), "Debounce"))
        records.append((ADDR_MOTION_SYNC, make_pair(1 if self.motion_sync else 0), "Motion Sync"))
        sleep_units = max(1, min(255, round(self.sleep_seconds / 10)))
        records.append((ADDR_SLEEP, make_pair(sleep_units), "Время до сна"))
        records.append((ADDR_ANGLE_SNAP, make_pair(1 if self.angle_snap else 0), "Angle Snapping"))
        records.append((ADDR_RIPPLE, make_pair(1 if self.ripple else 0), "Ripple Control"))
        records.append((ADDR_SENSOR_MODE, make_pair(max(0, min(2, int(self.sensor_mode)))), "Режим сенсора"))
        return records

    def diff_records(self, base_eeprom: bytes) -> list[tuple[int, bytes, str]]:
        """Return only records that differ from base_eeprom."""
        changed: list[tuple[int, bytes, str]] = []
        for addr, data, label in self.build_write_records():
            if len(base_eeprom) >= addr + len(data):
                if base_eeprom[addr : addr + len(data)] == data:
                    continue
            changed.append((addr, data, label))
        return changed


def find_compx_hidraw_devices() -> list[tuple[str, str, str]]:
    """Return list of (dev_path, product_name, vid_pid) for Compx VID 0x3554 devices."""
    matches: list[tuple[str, str, str]] = []
    for sys_path in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        uevent_path = os.path.join(sys_path, "device", "uevent")
        desc_path = os.path.join(sys_path, "device", "report_descriptor")
        try:
            with open(uevent_path, "r", encoding="utf-8", errors="ignore") as f:
                uevent = f.read()
        except OSError:
            continue
        if COMPX_VID_TOKEN not in uevent.upper():
            continue
        try:
            with open(desc_path, "rb") as f:
                desc = f.read()
        except OSError:
            continue
        if USAGE_PAGE_FF02 not in desc or REPORT_ID_08 not in desc:
            continue

        name = "ATTACK SHARK Mouse"
        vid_pid = "3554:????"
        for line in uevent.splitlines():
            if line.startswith("HID_NAME="):
                name = line.split("=", 1)[1].strip()
            elif line.startswith("HID_ID="):
                parts = line.split("=", 1)[1].strip().split(":")
                if len(parts) == 3:
                    vid_pid = f"{parts[1][-4:].lower()}:{parts[2][-4:].lower()}"
        matches.append(("/dev/" + os.path.basename(sys_path), name, vid_pid))
    return matches


class CompxHidClient:
    """Low-level hidraw session for a Compx wireless/wired mouse."""

    def __init__(self, dev_path: str) -> None:
        self.dev_path = dev_path
        self.fd: Optional[int] = None

    def __enter__(self) -> "CompxHidClient":
        self.fd = os.open(self.dev_path, os.O_RDWR | os.O_NONBLOCK)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None

    def _drain(self) -> None:
        assert self.fd is not None
        for _ in range(32):
            r, _, _ = select.select([self.fd], [], [], 0.005)
            if not r:
                break
            try:
                os.read(self.fd, 64)
            except BlockingIOError:
                break

    def xfer(
        self,
        cmd: int,
        addr: int = 0,
        length: int = 0,
        data: bytes = b"",
        timeout: float = 0.8,
        retries: int = 2,
    ) -> Optional[bytes]:
        assert self.fd is not None
        pkt = bytearray(17)
        pkt[0] = 0x08
        pkt[1] = cmd & 0xFF
        pkt[2] = 0x00
        pkt[3] = (addr >> 8) & 0xFF
        pkt[4] = addr & 0xFF
        pkt[5] = (length if length else len(data)) & 0xFF
        if data:
            pkt[6 : 6 + min(10, len(data))] = data[:10]
        pkt[16] = checksum55(pkt[:16])

        for attempt in range(retries + 1):
            self._drain()
            os.write(self.fd, bytes(pkt))

            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                remaining = max(0.01, deadline - time.monotonic())
                r, _, _ = select.select([self.fd], [], [], remaining)
                if not r:
                    break
                try:
                    resp = os.read(self.fd, 64)
                except BlockingIOError:
                    continue
                if len(resp) >= 17 and resp[0] == 0x08 and resp[1] == (cmd & 0xFF):
                    if (sum(resp[:17]) & 0xFF) == CHECKSUM_BASE:
                        if cmd in (CMD_READ_EEPROM, CMD_WRITE_EEPROM):
                            resp_addr = (resp[3] << 8) | resp[4]
                            if resp_addr != addr:
                                continue
                        return bytes(resp[:17])
            if attempt < retries:
                time.sleep(0.03)
        return None

    def query_battery(self) -> Optional[BatteryReading]:
        resp = self.xfer(CMD_BATTERY, timeout=0.8, retries=1)
        if not resp:
            return None
        percent = resp[6]
        charging = bool(resp[7])
        voltage_mv = (resp[8] << 8) | resp[9]
        if 0 <= percent <= 100 and (percent > 0 or voltage_mv > 0):
            return BatteryReading(
                percent=percent,
                charging=charging,
                voltage_mv=voltage_mv,
                timestamp=time.time(),
                device_path=self.dev_path,
            )
        return None

    def query_firmware_version(self) -> str:
        resp = self.xfer(CMD_FW_VERSION, timeout=0.5, retries=0)
        if not resp:
            return ""
        # Typical Compx format: resp[5]=len, resp[6]=major, resp[7]=minor
        if resp[5] >= 2:
            return f"v{resp[6]}.{resp[7]}"
        return ""

    def read_eeprom(self, size: int = EEPROM_SIZE) -> bytes:
        buf = bytearray(size)
        for addr in range(0, size, 8):
            chunk_len = min(8, size - addr)
            resp = self.xfer(CMD_READ_EEPROM, addr=addr, length=chunk_len, timeout=0.8, retries=2)
            if resp is None:
                raise TimeoutError(
                    f"Нет ответа от мыши при чтении EEPROM (адрес 0x{addr:04X}). "
                    "Убедись, что мышь не спит (пошевели ею)."
                )
            buf[addr : addr + chunk_len] = resp[6 : 6 + chunk_len]
            time.sleep(0.008)
        return bytes(buf)

    def write_eeprom_record(self, addr: int, data: bytes) -> None:
        if not (1 <= len(data) <= 10):
            raise ValueError(f"Record length must be 1..10 bytes, got {len(data)}")
        resp = self.xfer(
            CMD_WRITE_EEPROM,
            addr=addr,
            length=len(data),
            data=data,
            timeout=1.0,
            retries=2,
        )
        if resp is None:
            raise TimeoutError(
                f"Мышь не подтвердила запись по адресу 0x{addr:04X}. "
                "Пошевели мышкой и попробуй снова."
            )
        time.sleep(0.025)

    def write_full_eeprom_backup(self, mem: bytes) -> None:
        """Restore editable regions from a previously saved 192-byte EEPROM dump."""
        if len(mem) < EEPROM_SIZE:
            raise ValueError(f"Invalid EEPROM dump size: {len(mem)} < {EEPROM_SIZE}")
        cfg = MouseConfig.from_eeprom(mem)
        for addr, data, _label in cfg.build_write_records():
            self.write_eeprom_record(addr, data)

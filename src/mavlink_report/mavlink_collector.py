"""MAVLink recording and telemetry summarisation."""

from __future__ import annotations

import math
import statistics
import struct
import time
from pathlib import Path
from typing import Any

from pymavlink import mavutil

from .errors import CaptureError
from .models import MavlinkSummary, StatusText


def _set_dialect(dialect: str) -> None:
    try:
        mavutil.set_dialect(dialect)
    except Exception as exc:
        raise CaptureError(f"无法加载 MAVLink dialect {dialect!r}: {exc}") from exc


def _enum_name(enum_name: str, value: int, fallback: str) -> str:
    try:
        return str(mavutil.mavlink.enums[enum_name][value].name)
    except (KeyError, AttributeError, TypeError):
        return f"{fallback}({value})"


def _severity_name(value: int) -> str:
    return _enum_name("MAV_SEVERITY", value, "MAV_SEVERITY")


def _message_timestamp(msg: Any, fallback: float) -> float:
    timestamp = getattr(msg, "_timestamp", None)
    if isinstance(timestamp, (int, float)) and math.isfinite(timestamp):
        return float(timestamp)
    return fallback


def _decode_text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace").rstrip("\x00").strip()
    return str(value).rstrip("\x00").strip()


class _MavlinkAccumulator:
    """Incrementally collect metrics while messages are read."""

    def __init__(self, dialect: str, sample_interval_s: float) -> None:
        self.dialect = dialect
        self.sample_interval_s = max(0.01, sample_interval_s)
        self.start_time: float | None = None
        self.end_time: float | None = None
        self.message_count = 0
        self.messages_by_type: dict[str, int] = {}
        self.systems: set[int] = set()
        self.components: set[tuple[int, int]] = set()
        self.sequence_last: dict[tuple[int, int], int] = {}
        self.seq_gap_count = 0
        self.heartbeat_groups: dict[tuple[int, int], dict[str, Any]] = {}
        self.status_texts: list[StatusText] = []
        self.warnings: list[str] = []
        self.buckets: dict[int, dict[str, Any]] = {}
        self.vehicle_type = ""
        self.autopilot = ""
        self.system_status = ""
        self.battery_voltage_min_v: float | None = None
        self.battery_voltage_last_v: float | None = None
        self.battery_current_max_a: float | None = None
        self.battery_remaining_min_pct: float | None = None
        self.cpu_load_max_pct: float | None = None
        self.sensor_unhealthy_count: int | None = None
        self.gps_fix_type_min: int | None = None
        self.gps_satellites_min: int | None = None
        self.gps_hdop_max: float | None = None
        self.rc_rssi_min: int | None = None
        self.radio_rssi_min: int | None = None
        self.radio_remote_rssi_min: int | None = None
        self.radio_rxerrors: int | None = None
        self.statustext_error_count = 0
        self.statustext_warning_count = 0

    def _bucket(self, timestamp: float) -> dict[str, Any]:
        assert self.start_time is not None
        index = int((timestamp - self.start_time) / self.sample_interval_s)
        return self.buckets.setdefault(
            index,
            {"messages": 0, "heartbeats": 0, "updates": {}},
        )

    def process(self, msg: Any) -> None:
        msg_type = getattr(msg, "get_type", lambda: "")()
        if msg_type == "BAD_DATA" or not msg_type:
            return
        timestamp = _message_timestamp(msg, time.time())
        if self.start_time is None:
            self.start_time = timestamp
        self.end_time = timestamp
        self.message_count += 1
        self.messages_by_type[msg_type] = self.messages_by_type.get(msg_type, 0) + 1
        system = int(msg.get_srcSystem())
        component = int(msg.get_srcComponent())
        self.systems.add(system)
        self.components.add((system, component))
        bucket = self._bucket(timestamp)
        bucket["messages"] += 1

        seq = None
        try:
            seq = int(msg.get_seq())
        except (AttributeError, ValueError, TypeError):
            seq = None
        if seq is not None:
            key = (system, component)
            previous = self.sequence_last.get(key)
            if previous is not None:
                delta = (seq - previous - 1) % 256
                # Very large "gaps" are almost certainly a reconnect or out-of-order frame.
                if 0 < delta <= 64:
                    self.seq_gap_count += delta
            self.sequence_last[key] = seq

        if msg_type == "HEARTBEAT":
            group = self.heartbeat_groups.setdefault(
                (system, component),
                {"times": [], "vehicle_type": "", "autopilot": "", "system_status": ""},
            )
            group["times"].append(timestamp)
            try:
                group["vehicle_type"] = _enum_name("MAV_TYPE", int(msg.type), "MAV_TYPE")
                group["autopilot"] = _enum_name("MAV_AUTOPILOT", int(msg.autopilot), "MAV_AUTOPILOT")
                group["system_status"] = _enum_name("MAV_STATE", int(msg.system_status), "MAV_STATE")
            except (AttributeError, TypeError, ValueError):
                pass
            bucket["heartbeats"] += 1
            return

        if msg_type == "SYS_STATUS":
            updates: dict[str, Any] = {}
            voltage = getattr(msg, "voltage_battery", None)
            if isinstance(voltage, (int, float)) and 0 <= voltage < 65535:
                volts = float(voltage) / 1000.0
                self.battery_voltage_min_v = (
                    volts
                    if self.battery_voltage_min_v is None
                    else min(self.battery_voltage_min_v, volts)
                )
                self.battery_voltage_last_v = volts
                updates["battery_voltage_v"] = volts
            current = getattr(msg, "current_battery", None)
            if isinstance(current, (int, float)) and current >= 0:
                amps = float(current) / 100.0
                self.battery_current_max_a = (
                    amps
                    if self.battery_current_max_a is None
                    else max(self.battery_current_max_a, amps)
                )
                updates["battery_current_a"] = amps
            remaining = getattr(msg, "battery_remaining", None)
            if isinstance(remaining, (int, float)) and 0 <= remaining <= 100:
                percent = float(remaining)
                self.battery_remaining_min_pct = (
                    percent
                    if self.battery_remaining_min_pct is None
                    else min(self.battery_remaining_min_pct, percent)
                )
                updates["battery_remaining_pct"] = percent
            load = getattr(msg, "load", None)
            if isinstance(load, (int, float)) and 0 <= load <= 1000:
                percent = float(load) / 10.0
                self.cpu_load_max_pct = (
                    percent if self.cpu_load_max_pct is None else max(self.cpu_load_max_pct, percent)
                )
                updates["cpu_load_pct"] = percent
            present = int(getattr(msg, "onboard_control_sensors_present", 0) or 0)
            health = int(getattr(msg, "onboard_control_sensors_health", 0) or 0)
            unhealthy = (present & ~health & 0xFFFFFFFF).bit_count()
            self.sensor_unhealthy_count = (
                unhealthy
                if self.sensor_unhealthy_count is None
                else max(self.sensor_unhealthy_count, unhealthy)
            )
            bucket["updates"].update(updates)
            return

        if msg_type == "GPS_RAW_INT":
            updates = {}
            fix_type = getattr(msg, "fix_type", None)
            if isinstance(fix_type, (int, float)):
                value = int(fix_type)
                self.gps_fix_type_min = (
                    value if self.gps_fix_type_min is None else min(self.gps_fix_type_min, value)
                )
                updates["gps_fix_type"] = value
            satellites = getattr(msg, "satellites_visible", None)
            if isinstance(satellites, (int, float)) and 0 <= satellites < 255:
                value = int(satellites)
                self.gps_satellites_min = (
                    value
                    if self.gps_satellites_min is None
                    else min(self.gps_satellites_min, value)
                )
                updates["gps_satellites"] = value
            eph = getattr(msg, "eph", None)
            if isinstance(eph, (int, float)) and 0 <= eph < 65535:
                hdop = float(eph) / 100.0
                self.gps_hdop_max = (
                    hdop if self.gps_hdop_max is None else max(self.gps_hdop_max, hdop)
                )
                updates["gps_hdop"] = hdop
            bucket["updates"].update(updates)
            return

        if msg_type == "RC_CHANNELS":
            rssi = getattr(msg, "rssi", None)
            if isinstance(rssi, (int, float)) and 0 <= rssi < 255:
                value = int(rssi)
                self.rc_rssi_min = (
                    value if self.rc_rssi_min is None else min(self.rc_rssi_min, value)
                )
                bucket["updates"]["rc_rssi"] = value
            return

        if msg_type == "RADIO_STATUS":
            updates = {}
            for field, target in (
                ("rssi", "radio_rssi_min"),
                ("remrssi", "radio_remote_rssi_min"),
            ):
                value = getattr(msg, field, None)
                if isinstance(value, (int, float)) and 0 <= value < 255:
                    old = getattr(self, target)
                    setattr(self, target, int(value) if old is None else min(old, int(value)))
            rssi = getattr(msg, "rssi", None)
            if isinstance(rssi, (int, float)) and 0 <= rssi < 255:
                updates["radio_rssi"] = int(rssi)
            rxerrors = getattr(msg, "rxerrors", None)
            if isinstance(rxerrors, (int, float)):
                self.radio_rxerrors = int(rxerrors)
            bucket["updates"].update(updates)
            return

        if msg_type == "STATUSTEXT":
            severity = int(getattr(msg, "severity", 6))
            text = _decode_text(getattr(msg, "text", ""))
            if severity <= 3:
                self.statustext_error_count += 1
            elif severity == 4:
                self.statustext_warning_count += 1
            if severity <= 4:
                self.status_texts.append(
                    StatusText(
                        time_s=(timestamp - (self.start_time or timestamp)),
                        severity=severity,
                        severity_name=_severity_name(severity),
                        text=text,
                    )
                )
            return

    def finish(self, source: str) -> MavlinkSummary:
        if self.start_time is None or self.message_count == 0:
            raise CaptureError(
                "未收到任何 MAVLink 消息。请检查连接地址、波特率、dialect 和触发/线路。"
            )
        duration = max(0.0, (self.end_time or self.start_time) - self.start_time)
        primary = None
        if self.heartbeat_groups:
            primary = max(
                self.heartbeat_groups.items(),
                key=lambda item: (len(item[1]["times"]), -item[0][0], -item[0][1]),
            )
        primary_system = None
        primary_component = None
        heartbeat_hz = None
        heartbeat_jitter_ms = None
        if primary is not None:
            (primary_system, primary_component), group = primary
            times = group["times"]
            if duration > 0:
                heartbeat_hz = len(times) / duration
            if len(times) >= 3:
                intervals = [
                    later - earlier
                    for earlier, later in zip(times[:-1], times[1:])
                    if later > earlier
                ]
                if intervals:
                    heartbeat_jitter_ms = statistics.pstdev(intervals) * 1000.0
            self.vehicle_type = group["vehicle_type"]
            self.autopilot = group["autopilot"]
            self.system_status = group["system_status"]
        message_rate = self.message_count / duration if duration > 0 else None
        loss = (
            self.seq_gap_count / (self.message_count + self.seq_gap_count) * 100.0
            if self.message_count > 0
            else None
        )
        timeline: list[dict[str, float | int | None]] = []
        if self.buckets:
            state: dict[str, Any] = {}
            max_bin = max(self.buckets)
            for index in range(max_bin + 1):
                bucket = self.buckets.get(index)
                messages = 0
                heartbeats = 0
                if bucket:
                    state.update(bucket["updates"])
                    messages = int(bucket["messages"])
                    heartbeats = int(bucket["heartbeats"])
                row: dict[str, float | int | None] = {
                    "t": index * self.sample_interval_s,
                    "messages": messages,
                    "message_rate_hz": (
                        messages / self.sample_interval_s if duration > 0 else None
                    ),
                    "heartbeats": heartbeats,
                }
                row.update({key: state.get(key) for key in (
                    "battery_voltage_v",
                    "battery_current_a",
                    "battery_remaining_pct",
                    "cpu_load_pct",
                    "gps_fix_type",
                    "gps_satellites",
                    "gps_hdop",
                    "rc_rssi",
                    "radio_rssi",
                )})
                timeline.append(row)
        self.status_texts.sort(key=lambda item: item.time_s)
        return MavlinkSummary(
            source=source,
            dialect=self.dialect,
            duration_s=duration,
            message_count=self.message_count,
            message_rate_hz=message_rate,
            messages_by_type=dict(
                sorted(self.messages_by_type.items(), key=lambda item: (-item[1], item[0]))
            ),
            system_count=len(self.systems),
            component_count=len(self.components),
            primary_system=primary_system,
            primary_component=primary_component,
            vehicle_type=self.vehicle_type,
            autopilot=self.autopilot,
            system_status=self.system_status,
            heartbeat_hz=heartbeat_hz,
            heartbeat_jitter_ms=heartbeat_jitter_ms,
            seq_gap_count=self.seq_gap_count,
            seq_loss_pct=loss,
            battery_voltage_min_v=self.battery_voltage_min_v,
            battery_voltage_last_v=self.battery_voltage_last_v,
            battery_current_max_a=self.battery_current_max_a,
            battery_remaining_min_pct=self.battery_remaining_min_pct,
            cpu_load_max_pct=self.cpu_load_max_pct,
            sensor_unhealthy_count=self.sensor_unhealthy_count,
            gps_fix_type_min=self.gps_fix_type_min,
            gps_satellites_min=self.gps_satellites_min,
            gps_hdop_max=self.gps_hdop_max,
            rc_rssi_min=self.rc_rssi_min,
            radio_rssi_min=self.radio_rssi_min,
            radio_remote_rssi_min=self.radio_remote_rssi_min,
            radio_rxerrors=self.radio_rxerrors,
            statustext_error_count=self.statustext_error_count,
            statustext_warning_count=self.statustext_warning_count,
            status_texts=self.status_texts,
            timeline=timeline,
            warnings=self.warnings,
        )

def analyze_mavlink_file(
    path: str | Path,
    *,
    dialect: str = "common",
    source: str | None = None,
    sample_interval_s: float = 1.0,
) -> MavlinkSummary:
    """Parse a MAVLink ``.tlog`` file."""
    _set_dialect(dialect)
    connection_path = Path(path).expanduser()
    if not connection_path.is_file():
        raise CaptureError(f"找不到 MAVLink 波形文件: {connection_path}")
    try:
        connection = mavutil.mavlink_connection(str(connection_path), dialect=dialect)
    except Exception as exc:
        raise CaptureError(f"无法打开 MAVLink 文件 {connection_path}: {exc}") from exc
    accumulator = _MavlinkAccumulator(dialect, sample_interval_s)
    try:
        while True:
            msg = connection.recv_match(blocking=False)
            if msg is None:
                break
            accumulator.process(msg)
    except Exception as exc:
        raise CaptureError(f"解析 MAVLink 文件失败 {connection_path}: {exc}") from exc
    finally:
        try:
            connection.close()
        except Exception:
            pass
    return accumulator.finish(source or str(connection_path))


def record_mavlink_live(
    connection_spec: str,
    dialect: str,
    duration_s: float,
    out_path: str | Path,
) -> int:
    """Read a live MAVLink connection and record a standard tlog."""
    _set_dialect(dialect)
    started = time.monotonic()
    deadline = started + max(0.1, duration_s)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    try:
        connection = mavutil.mavlink_connection(connection_spec, dialect=dialect)
    except Exception as exc:
        raise CaptureError(
            f"无法打开 MAVLink 连接 {connection_spec!r}: {exc}"
        ) from exc
    try:
        with out.open("wb") as raw_file:
            while time.monotonic() < deadline:
                remaining = deadline - time.monotonic()
                msg = connection.recv_match(blocking=True, timeout=min(0.25, max(0.01, remaining)))
                if msg is None:
                    continue
                if getattr(msg, "get_type", lambda: "")() == "BAD_DATA":
                    continue
                timestamp = _message_timestamp(msg, time.time())
                raw_file.write(struct.pack(">Q", int(timestamp * 1_000_000)))
                raw_file.write(msg.get_msgbuf())
                count += 1
    except Exception as exc:
        raise CaptureError(
            f"采集 MAVLink 连接 {connection_spec!r} 失败: {exc}"
        ) from exc
    finally:
        try:
            connection.close()
        except Exception:
            pass
    if count == 0:
        raise CaptureError(
            f"{duration_s:g} 秒内没有收到 MAVLink 消息（{connection_spec}）"
        )
    return count

"""Deterministic synthetic MAVLink + DroneCAN logs for the offline demo."""

from __future__ import annotations

import math
import struct
from pathlib import Path
from typing import Any

import can
import dronecan
from can.io.canutils import CanutilsLogWriter
from dronecan import transport
from pymavlink.dialects.v20 import common as mavlink2

BASE_TS = 1_700_000_000.0
DURATION_S = 9.5
NODE_HEALTH = {10: 0, 11: 0, 12: 2}


def _heartbeat(t: float) -> Any:
    return mavlink2.MAVLink_heartbeat_message(
        type=2,
        autopilot=3,
        base_mode=81,
        custom_mode=0,
        system_status=4,
        mavlink_version=3,
    )


def _sys_status(t: float) -> Any:
    ratio = t / DURATION_S
    voltage_mv = int(12400 - 600 * ratio)
    current_ca = int(1850 + 180 * ratio + 40 * math.sin(t * 1.7))
    remaining = int(round(88 - 7 * ratio))
    load = int(430 + 120 * math.sin(t * 0.9) + 30 * math.sin(t * 2.3))
    sensors = 0x1FFF
    return mavlink2.MAVLink_sys_status_message(
        onboard_control_sensors_present=sensors,
        onboard_control_sensors_enabled=sensors,
        onboard_control_sensors_health=sensors,
        load=load,
        voltage_battery=voltage_mv,
        current_battery=current_ca,
        battery_remaining=remaining,
        drop_rate_comm=0,
        errors_comm=0,
        errors_count1=0,
        errors_count2=0,
        errors_count3=0,
        errors_count4=0,
    )


def _gps_raw(t: float) -> Any:
    return mavlink2.MAVLink_gps_raw_int_message(
        time_usec=int(t * 1_000_000),
        fix_type=3,
        lat=311_000_000 + int(t) * 2,
        lon=121_000_000 + int(t) * 3,
        alt=120_000,
        eph=80 + int(t) * 2,
        epv=120,
        vel=350,
        cog=9000,
        satellites_visible=12 + (int(t) % 3),
    )


def _rc_channels(t: float) -> Any:
    return mavlink2.MAVLink_rc_channels_message(
        time_boot_ms=int(t * 1000),
        chancount=8,
        chan1_raw=1500,
        chan2_raw=1500,
        chan3_raw=1100,
        chan4_raw=1500,
        chan5_raw=1500,
        chan6_raw=1500,
        chan7_raw=1500,
        chan8_raw=1500,
        chan9_raw=0,
        chan10_raw=0,
        chan11_raw=0,
        chan12_raw=0,
        chan13_raw=0,
        chan14_raw=0,
        chan15_raw=0,
        chan16_raw=0,
        chan17_raw=0,
        chan18_raw=0,
        rssi=238 + int(t) % 8,
    )


def _radio_status(t: float) -> Any:
    return mavlink2.MAVLink_radio_status_message(
        rssi=188,
        remrssi=176,
        txbuf=94,
        noise=43,
        remnoise=48,
        rxerrors=0,
        fixed=0,
    )


def _vfr_hud(t: float) -> Any:
    return mavlink2.MAVLink_vfr_hud_message(
        airspeed=0.0,
        groundspeed=3.4,
        heading=90,
        throttle=38,
        alt=120.0,
        climb=0.1,
    )


def _warning_text() -> Any:
    return mavlink2.MAVLink_statustext_message(
        severity=4,
        text=b"PreArm: EKF compass variance",
    )


def _mavlink_events() -> list[tuple[float, Any]]:
    events: list[tuple[float, Any]] = []
    steps = int(round(DURATION_S * 2))
    for step in range(steps + 1):
        t = step / 2.0
        events.append((t, _sys_status(t)))
        events.append((t, _rc_channels(t)))
        if step % 2 == 0:
            events.append((t, _heartbeat(t)))
            events.append((t, _gps_raw(t)))
            events.append((t, _radio_status(t)))
            events.append((t, _vfr_hud(t)))
        if math.isclose(t, 6.0):
            events.append((t, _warning_text()))
    events.sort(key=lambda item: item[0])
    return events


def generate_mavlink_demo_log(path: str | Path) -> int:
    """Write a valid MAVLink v2 tlog with two deliberate sequence gaps."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    mav = mavlink2.MAVLink(None)
    mav.srcSystem = 1
    mav.srcComponent = 1
    next_seq = 0
    pending_gaps = [3.0, 7.0]
    count = 0
    with out.open("wb") as handle:
        for timestamp_offset, message in _mavlink_events():
            while pending_gaps and timestamp_offset >= pending_gaps[0]:
                next_seq = (next_seq + 1) % 256
                pending_gaps.pop(0)
            mav.seq = next_seq
            raw = message.pack(mav)
            handle.write(struct.pack(">Q", int((BASE_TS + timestamp_offset) * 1_000_000)))
            handle.write(raw)
            next_seq = (next_seq + 1) % 256
            count += 1
    return count


def _dronecan_messages() -> list[can.Message]:
    messages: list[can.Message] = []
    transfer_ids: dict[int, int] = {}
    for offset in range(int(DURATION_S) + 1):
        for node_id, health in NODE_HEALTH.items():
            status = dronecan.uavcan.protocol.NodeStatus()
            status.uptime_sec = 100 + node_id * 10 + offset
            status.health = health
            status.mode = status.MODE_OPERATIONAL
            status.sub_mode = 0
            status.vendor_specific_status_code = 0
            transfer_id = transfer_ids.get(node_id, 0)
            transfer_ids[node_id] = (transfer_id + 1) % 32
            transfer = transport.Transfer(
                payload=status,
                transfer_id=transfer_id,
                source_node_id=node_id,
                transfer_priority=30,
            )
            for frame in transfer.to_frames():
                messages.append(
                    can.Message(
                        timestamp=BASE_TS + offset,
                        arbitration_id=frame.message_id,
                        is_extended_id=True,
                        data=bytes(frame.bytes),
                        channel="can0",
                    )
                )
    return messages


def _sensor_messages() -> list[can.Message]:
    messages: list[can.Message] = []
    steps = int(round(9.8 / 0.2))
    for step in range(steps + 1):
        timestamp = BASE_TS + step * 0.2
        messages.append(
            can.Message(
                timestamp=timestamp,
                arbitration_id=0x123,
                is_extended_id=False,
                data=bytes((step & 0xFF, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08)),
                channel="can0",
            )
        )
        messages.append(
            can.Message(
                timestamp=timestamp + 0.07,
                arbitration_id=0x2AB,
                is_extended_id=False,
                data=bytes((0xAA, step & 0xFF, 0x55, 0x10)),
                channel="can0",
            )
        )
    return messages


def generate_can_demo_log(path: str | Path) -> int:
    """Write a candump-compatible log with three DroneCAN nodes and raw traffic."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    messages = _dronecan_messages() + _sensor_messages()
    messages.sort(key=lambda item: item.timestamp)
    with CanutilsLogWriter(str(out), channel="can0") as writer:
        for message in messages:
            writer.on_message_received(message)
    return len(messages)


def generate_demo_files(directory: str | Path) -> tuple[Path, Path]:
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    mavlink_path = out / "mavlink.tlog"
    can_path = out / "can.log"
    generate_mavlink_demo_log(mavlink_path)
    generate_can_demo_log(can_path)
    return mavlink_path, can_path

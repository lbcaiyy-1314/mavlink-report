"""Smoke tests for the live capture loops using virtual/UDP transports."""

from __future__ import annotations

import socket
import threading
import time
import uuid
from pathlib import Path

import can
from pymavlink.dialects.v20 import common as mavlink2

from mavlink_report.can_collector import analyze_can_file, record_can_live
from mavlink_report.mavlink_collector import analyze_mavlink_file, record_mavlink_live


def test_record_live_can_virtual(tmp_path: Path) -> None:
    channel = f"mavlink-report-test-{uuid.uuid4().hex[:8]}"
    out = tmp_path / "live-can.log"
    result: dict[str, object] = {}

    def record() -> None:
        try:
            result["count"] = record_can_live("virtual", channel, 500_000, 1.0, out)
        except Exception as exc:  # pragma: no cover - surfaced by assertion below
            result["error"] = exc

    thread = threading.Thread(target=record)
    thread.start()
    time.sleep(0.35)
    sender = can.Bus(interface="virtual", channel=channel)
    try:
        for index in range(20):
            sender.send(
                can.Message(
                    arbitration_id=0x123,
                    is_extended_id=False,
                    data=bytes((index, 1, 2, 3)),
                )
            )
            time.sleep(0.01)
    finally:
        sender.shutdown()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert "error" not in result, result.get("error")
    assert result["count"] == 20
    assert out.is_file()
    summary = analyze_can_file(out, bitrate_bps=500_000)
    assert summary.frame_count == 20
    assert summary.unique_ids == 1
    assert summary.top_ids[0].identifier == 0x123
    assert summary.top_ids[0].sample_data.startswith("00010203")


def test_record_live_mavlink_udp(tmp_path: Path) -> None:
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    out = tmp_path / "live-mavlink.tlog"
    mav = mavlink2.MAVLink(None)
    mav.srcSystem = 1
    mav.srcComponent = 1
    frames = []
    for sequence in range(8):
        mav.seq = sequence
        message = mavlink2.MAVLink_heartbeat_message(
            type=2,
            autopilot=3,
            base_mode=81,
            custom_mode=0,
            system_status=4,
            mavlink_version=3,
        )
        frames.append(message.pack(mav))
    result: dict[str, object] = {}

    def record() -> None:
        try:
            result["count"] = record_mavlink_live(
                f"udpin:127.0.0.1:{port}",
                "common",
                1.2,
                out,
            )
        except Exception as exc:  # pragma: no cover - surfaced by assertion below
            result["error"] = exc

    thread = threading.Thread(target=record)
    thread.start()
    time.sleep(0.4)
    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for frame in frames:
            sender.sendto(frame, ("127.0.0.1", port))
            time.sleep(0.05)
    finally:
        sender.close()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert "error" not in result, result.get("error")
    assert result["count"] == 8
    assert out.is_file()
    summary = analyze_mavlink_file(out, dialect="common")
    assert summary.message_count == 8
    assert summary.primary_system == 1
    assert summary.vehicle_type == "MAV_TYPE_QUADROTOR"
    assert summary.seq_gap_count == 0

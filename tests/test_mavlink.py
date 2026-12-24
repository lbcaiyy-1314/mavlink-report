from __future__ import annotations

from pathlib import Path

import pytest

from mavlink_report.errors import CaptureError
from mavlink_report.mavlink_collector import analyze_mavlink_file


def test_demo_tlog_metrics(demo_bundle_dir) -> None:
    bundle, _ = demo_bundle_dir
    summary = analyze_mavlink_file(bundle / "mavlink.tlog", dialect="common")
    assert summary.message_count == 81
    assert summary.duration_s == pytest.approx(9.5)
    assert summary.message_rate_hz == pytest.approx(81 / 9.5)
    assert summary.heartbeat_hz == pytest.approx(10 / 9.5)
    assert summary.heartbeat_jitter_ms == pytest.approx(0.0, abs=1e-6)
    assert summary.seq_gap_count == 2
    assert summary.seq_loss_pct == pytest.approx(2 / 83 * 100)
    assert summary.system_count == 1
    assert summary.component_count == 1
    assert summary.primary_system == 1
    assert summary.primary_component == 1
    assert summary.vehicle_type == "MAV_TYPE_QUADROTOR"
    assert summary.autopilot == "MAV_AUTOPILOT_ARDUPILOTMEGA"
    assert summary.system_status == "MAV_STATE_ACTIVE"
    assert summary.messages_by_type == {
        "RC_CHANNELS": 20,
        "SYS_STATUS": 20,
        "GPS_RAW_INT": 10,
        "HEARTBEAT": 10,
        "RADIO_STATUS": 10,
        "VFR_HUD": 10,
        "STATUSTEXT": 1,
    }


def test_demo_tlog_telemetry_values(demo_bundle_dir) -> None:
    bundle, _ = demo_bundle_dir
    summary = analyze_mavlink_file(bundle / "mavlink.tlog", dialect="common")
    assert summary.battery_voltage_min_v == pytest.approx(11.8)
    assert summary.battery_voltage_last_v == pytest.approx(11.8)
    assert summary.battery_current_max_a == pytest.approx(20.49)
    assert summary.battery_remaining_min_pct == pytest.approx(81.0)
    assert summary.cpu_load_max_pct == pytest.approx(57.5)
    assert summary.sensor_unhealthy_count == 0
    assert summary.gps_fix_type_min == 3
    assert summary.gps_satellites_min == 12
    assert summary.gps_hdop_max == pytest.approx(0.98)
    assert summary.rc_rssi_min == 238
    assert summary.radio_rssi_min == 188
    assert summary.radio_remote_rssi_min == 176
    assert summary.radio_rxerrors == 0
    assert summary.statustext_error_count == 0
    assert summary.statustext_warning_count == 1
    assert len(summary.status_texts) == 1
    assert summary.status_texts[0].severity_name == "MAV_SEVERITY_WARNING"
    assert summary.status_texts[0].text == "PreArm: EKF compass variance"
    assert len(summary.timeline) == 10
    assert summary.timeline[0]["messages"] == 8
    assert summary.timeline[-1]["t"] == pytest.approx(9.0)
    assert summary.timeline[0]["battery_voltage_v"] == pytest.approx(12.368)


def test_source_label_and_missing_input(tmp_path: Path) -> None:
    with pytest.raises(CaptureError, match="找不到"):
        analyze_mavlink_file(tmp_path / "missing.tlog")
    empty = tmp_path / "empty.tlog"
    empty.write_bytes(b"")
    with pytest.raises(CaptureError, match="未收到"):
        analyze_mavlink_file(empty)


def test_invalid_tlog_raises_capture_error(tmp_path: Path) -> None:
    broken = tmp_path / "broken.tlog"
    broken.write_bytes(b"not a mavlink log")
    with pytest.raises(CaptureError):
        analyze_mavlink_file(broken)

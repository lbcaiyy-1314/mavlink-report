from __future__ import annotations

from pathlib import Path

import pytest

from mavlink_report.can_collector import analyze_can_file
from mavlink_report.errors import CaptureError


def test_demo_can_metrics_and_dronecan_nodes(demo_bundle_dir) -> None:
    bundle, _ = demo_bundle_dir
    summary = analyze_can_file(
        bundle / "can.log",
        bitrate_bps=1_000_000,
    )
    assert summary.frame_count == 130
    assert summary.duration_s == pytest.approx(9.87, abs=0.001)
    assert summary.frame_rate_hz == pytest.approx(130 / 9.87, rel=0.01)
    assert summary.unique_ids == 5
    assert summary.error_frame_count == 0
    assert summary.bus_load_pct == pytest.approx(0.136, abs=0.01)
    counts = {f"0x{item.identifier:X}": item.count for item in summary.top_ids}
    assert counts["0x123"] == 50
    assert counts["0x2AB"] == 50
    assert counts["0x1E01550A"] == 10
    assert summary.top_ids[0].rate_hz == pytest.approx(50 / 9.87, rel=0.01)
    assert summary.dronecan is not None
    assert summary.dronecan.nodes_seen == 3
    assert summary.dronecan.nodes_online == 3
    assert summary.dronecan.unhealthy_nodes == 1
    assert summary.dronecan.decode_errors == 0
    nodes = {node.node_id: node for node in summary.dronecan.nodes}
    assert nodes[10].health_name == "OK"
    assert nodes[11].health_name == "OK"
    assert nodes[12].health_name == "ERROR"
    assert nodes[12].mode_name == "OPERATIONAL"
    assert nodes[12].health == 2
    assert nodes[12].node_id == 12
    assert summary.timeline
    assert summary.timeline[0]["t"] == 0.0
    assert summary.timeline[0]["frames"] > 0
    assert summary.timeline[0]["bus_load_pct"] is not None


def test_can_without_dronecan_reports_zero_nodes(tmp_path: Path) -> None:
    path = tmp_path / "raw.log"
    path.write_text(
        "(1700000000.000000) can0 123#0102\n"
        "(1700000000.100000) can0 456#AABBCC\n",
        encoding="utf-8",
    )
    summary = analyze_can_file(path, bitrate_bps=1_000_000)
    assert summary.frame_count == 2
    assert summary.unique_ids == 2
    assert summary.dronecan is not None
    assert summary.dronecan.nodes_seen == 0
    assert summary.dronecan.nodes_online == 0
    assert summary.bus_load_pct is not None


def test_missing_or_empty_can_log(tmp_path: Path) -> None:
    with pytest.raises(CaptureError, match="找不到"):
        analyze_can_file(tmp_path / "missing.log", bitrate_bps=1_000_000)
    empty = tmp_path / "empty.log"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(CaptureError, match="未收到"):
        analyze_can_file(empty, bitrate_bps=1_000_000)


def test_invalid_can_log(tmp_path: Path) -> None:
    bad = tmp_path / "bad.log"
    bad.write_text("not a can log\n", encoding="utf-8")
    with pytest.raises(CaptureError, match="解析 CAN"):
        analyze_can_file(bad, bitrate_bps=1_000_000)

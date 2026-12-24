from __future__ import annotations

import pytest

from mavlink_report.analysis import (
    analyze_bundle,
    evaluate_check,
    verdict_from_statuses,
)
from mavlink_report.config import CheckRule
from mavlink_report.storage import load_bundle_meta, save_bundle_meta


def test_check_pass_fail_warn_and_skip() -> None:
    rule = CheckRule(
        metric="heartbeat_hz",
        min=0.5,
        max=2.0,
        label="心跳频率",
    )
    passed = evaluate_check({"heartbeat_hz": 1.0}, rule)
    assert passed.status == "pass"
    assert passed.label == "心跳频率"
    assert passed.unit == "Hz"
    assert passed.section == "mavlink"
    assert passed.requirement == "0.500 – 2.000 Hz"
    assert "符合判据" in passed.message
    assert evaluate_check({"heartbeat_hz": 0.49}, rule).status == "fail"
    assert evaluate_check({"heartbeat_hz": 2.01}, rule).status == "fail"
    skipped = evaluate_check({}, rule)
    assert skipped.status == "skip"
    assert skipped.value is None
    assert "无法判定" in skipped.message


def test_warning_thresholds_and_empty_unit() -> None:
    rule = CheckRule(metric="seq_loss_pct", max=5.0, warn_max=0.5)
    warning = evaluate_check({"seq_loss_pct": 2.41}, rule)
    assert warning.status == "warn"
    assert warning.requirement == "≤ 5.00 %（建议 ≤ 0.50 %）"
    assert "高于建议上限" in warning.message
    assert evaluate_check({"seq_loss_pct": 0.5}, rule).status == "pass"
    assert evaluate_check({"seq_loss_pct": 5.01}, rule).status == "fail"

    gps = CheckRule(metric="gps_fix_type_min", min=3)
    assert evaluate_check({"gps_fix_type_min": 3}, gps).requirement == "≥ 3"
    lower_warn = evaluate_check(
        {"heartbeat_hz": 0.4},
        CheckRule(metric="heartbeat_hz", min=0.5, warn_min=0.8),
    )
    # 0.4 is below the hard minimum, so FAIL wins over WARN.
    assert lower_warn.status == "fail"


def test_verdict_priority() -> None:
    assert verdict_from_statuses(["skip", "pass"]) == "pass"
    assert verdict_from_statuses(["pass", "warn"]) == "warn"
    assert verdict_from_statuses(["warn", "fail", "pass"]) == "fail"
    assert verdict_from_statuses(["skip"]) == "skip"
    assert verdict_from_statuses([]) == "info"


def test_demo_report_counts(demo_report) -> None:
    report, _, _ = demo_report
    assert report.overall == "fail"
    counts = report.counts()
    assert counts == {
        "pass": 13,
        "warn": 1,
        "fail": 1,
        "skip": 0,
        "total": 15,
        "sources": 2,
    }
    statuses = {check.metric: check.status for check in report.checks}
    assert statuses["seq_loss_pct"] == "warn"
    assert statuses["dronecan_unhealthy_nodes"] == "fail"
    assert report.metrics["heartbeat_hz"] == pytest.approx(10 / 9.5)
    assert report.metrics["can_frame_count"] == 130
    data = report.to_dict()
    assert data["sources"]["mavlink"]["file"] == "mavlink.tlog"
    assert data["sources"]["can"]["kind"] == "demo"
    assert data["summary"]["checks"] == 15


def test_checks_for_absent_source_are_filtered(demo_bundle_dir) -> None:
    bundle, config = demo_bundle_dir
    meta = load_bundle_meta(bundle)
    meta.can = None
    save_bundle_meta(meta, bundle)
    report = analyze_bundle(bundle, config)
    assert report.can is None
    assert report.mavlink is not None
    assert {check.section for check in report.checks} == {"mavlink"}
    assert len(report.checks) == 9
    assert report.overall == "warn"
    assert report.source_files == {"mavlink": "mavlink.tlog"}

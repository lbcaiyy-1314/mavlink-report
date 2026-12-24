"""Build metrics, threshold checks and the final report model."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Iterable

from . import __version__
from .can_collector import analyze_can_file
from .config import AppConfig, CheckRule
from .errors import ConfigError
from .mavlink_collector import analyze_mavlink_file
from .metrics import METRICS, format_metric, format_number
from .models import (
    AnalysisReport,
    CanSummary,
    CheckResult,
    MavlinkSummary,
    ReportMeta,
)
from .storage import BundleMeta, load_bundle_meta, safe_relative


def _range_phrase(
    metric: str,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
    prefix: str = "",
) -> str | None:
    unit = METRICS[metric].unit
    if minimum is not None and maximum is not None:
        body = f"{format_number(metric, minimum)} – {format_number(metric, maximum)}"
    elif minimum is not None:
        body = f"≥ {format_number(metric, minimum)}"
    elif maximum is not None:
        body = f"≤ {format_number(metric, maximum)}"
    else:
        return None
    if unit:
        body += f" {unit}"
    return f"{prefix}{body}".strip()


def _requirement_text(rule: CheckRule) -> str:
    hard = _range_phrase(rule.metric, minimum=rule.min, maximum=rule.max)
    warning = _range_phrase(
        rule.metric,
        minimum=rule.warn_min,
        maximum=rule.warn_max,
        prefix="建议 ",
    )
    if hard and warning:
        return f"{hard}（{warning}）"
    if hard:
        return hard
    if warning:
        return warning
    return "—"


def evaluate_check(metrics: dict[str, float], rule: CheckRule) -> CheckResult:
    definition = METRICS[rule.metric]
    label = rule.label or definition.label
    value = metrics.get(rule.metric)
    requirement = _requirement_text(rule)
    if value is None:
        return CheckResult(
            metric=rule.metric,
            label=label,
            value=None,
            unit=definition.unit,
            section=definition.section,
            status="skip",
            requirement=requirement,
            message="未收到该指标所需消息，无法判定",
            rule=rule.bounds(),
        )
    value = float(value)
    formatted = format_metric(rule.metric, value)
    status = "pass"
    message = f"实测 {formatted}，符合判据"
    if rule.min is not None and value < rule.min:
        status = "fail"
        message = f"实测 {formatted}，低于下限 {format_metric(rule.metric, rule.min)}"
    elif rule.max is not None and value > rule.max:
        status = "fail"
        message = f"实测 {formatted}，高于上限 {format_metric(rule.metric, rule.max)}"
    elif rule.warn_min is not None and value < rule.warn_min:
        status = "warn"
        message = (
            f"实测 {formatted}，低于建议下限 "
            f"{format_metric(rule.metric, rule.warn_min)}"
        )
    elif rule.warn_max is not None and value > rule.warn_max:
        status = "warn"
        message = (
            f"实测 {formatted}，高于建议上限 "
            f"{format_metric(rule.metric, rule.warn_max)}"
        )
    return CheckResult(
        metric=rule.metric,
        label=label,
        value=value,
        unit=definition.unit,
        section=definition.section,
        status=status,
        requirement=requirement,
        message=message,
        rule=rule.bounds(),
    )


def verdict_from_statuses(statuses: Iterable[str]) -> str:
    present = set(statuses)
    for status in ("fail", "warn", "pass", "skip"):
        if status in present:
            return status
    return "info"


def metrics_from_mavlink(summary: MavlinkSummary) -> dict[str, float]:
    values = {
        "message_count": summary.message_count,
        "message_rate_hz": summary.message_rate_hz,
        "system_count": summary.system_count,
        "component_count": summary.component_count,
        "heartbeat_hz": summary.heartbeat_hz,
        "heartbeat_jitter_ms": summary.heartbeat_jitter_ms,
        "seq_gap_count": summary.seq_gap_count,
        "seq_loss_pct": summary.seq_loss_pct,
        "battery_voltage_min_v": summary.battery_voltage_min_v,
        "battery_voltage_last_v": summary.battery_voltage_last_v,
        "battery_current_max_a": summary.battery_current_max_a,
        "battery_remaining_min_pct": summary.battery_remaining_min_pct,
        "cpu_load_max_pct": summary.cpu_load_max_pct,
        "sensor_unhealthy_count": summary.sensor_unhealthy_count,
        "gps_fix_type_min": summary.gps_fix_type_min,
        "gps_satellites_min": summary.gps_satellites_min,
        "gps_hdop_max": summary.gps_hdop_max,
        "rc_rssi_min": summary.rc_rssi_min,
        "radio_rssi_min": summary.radio_rssi_min,
        "radio_remote_rssi_min": summary.radio_remote_rssi_min,
        "radio_rxerrors": summary.radio_rxerrors,
        "statustext_error_count": summary.statustext_error_count,
        "statustext_warning_count": summary.statustext_warning_count,
    }
    return {key: float(value) for key, value in values.items() if value is not None}


def metrics_from_can(summary: CanSummary) -> dict[str, float]:
    values: dict[str, float | int | None] = {
        "can_frame_count": summary.frame_count,
        "can_frame_rate_hz": summary.frame_rate_hz,
        "can_unique_ids": summary.unique_ids,
        "can_error_frames": summary.error_frame_count,
        "can_bus_load_pct": summary.bus_load_pct,
    }
    if summary.dronecan is not None:
        values.update(
            {
                "dronecan_nodes_seen": summary.dronecan.nodes_seen,
                "dronecan_nodes_online": summary.dronecan.nodes_online,
                "dronecan_unhealthy_nodes": summary.dronecan.unhealthy_nodes,
                "dronecan_decode_errors": summary.dronecan.decode_errors,
            }
        )
    return {key: float(value) for key, value in values.items() if value is not None}


def build_report(
    *,
    meta: ReportMeta,
    captured_at: str,
    mavlink: MavlinkSummary | None,
    can: CanSummary | None,
    source_labels: dict[str, str],
    source_kind: dict[str, str],
    config: AppConfig,
    warnings: list[str] | None = None,
    source_files: dict[str, str] | None = None,
) -> AnalysisReport:
    if mavlink is None and can is None:
        raise ConfigError("采集包中没有可分析的数据源")
    present_sections = set()
    metrics: dict[str, float] = {}
    if mavlink is not None:
        present_sections.add("mavlink")
        metrics.update(metrics_from_mavlink(mavlink))
    if can is not None:
        present_sections.add("can")
        metrics.update(metrics_from_can(can))

    checks: list[CheckResult] = []
    for rule in config.checks.values():
        if METRICS[rule.metric].section not in present_sections:
            continue
        checks.append(evaluate_check(metrics, rule))
    overall = verdict_from_statuses(check.status for check in checks)
    report_warnings = list(warnings or [])
    if mavlink is not None:
        report_warnings.extend(mavlink.warnings)
    if can is not None:
        report_warnings.extend(can.warnings)
    return AnalysisReport(
        meta=meta,
        generated_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        captured_at=captured_at,
        tool_version=__version__,
        mavlink=mavlink,
        can=can,
        metrics=metrics,
        checks=checks,
        overall=overall,
        warnings=report_warnings,
        source_labels=source_labels,
        source_kind=source_kind,
        source_files=dict(source_files or {}),
    )


def analyze_bundle(bundle_dir: str | Path, config: AppConfig) -> AnalysisReport:
    """Re-parse raw evidence in a capture bundle and apply current thresholds."""
    base = Path(bundle_dir).expanduser().resolve()
    meta: BundleMeta = load_bundle_meta(base)
    mavlink = None
    can = None
    source_labels: dict[str, str] = {}
    source_kind: dict[str, str] = {}
    source_files: dict[str, str] = {}
    if meta.mavlink is not None:
        path = safe_relative(base, meta.mavlink.file, what="mavlink")
        mavlink = analyze_mavlink_file(
            path,
            dialect=meta.mavlink.dialect or config.mavlink.dialect,
            source=meta.mavlink.label,
            sample_interval_s=config.capture.sample_interval_s,
        )
        source_labels["mavlink"] = meta.mavlink.label
        source_kind["mavlink"] = meta.mavlink.kind
        source_files["mavlink"] = meta.mavlink.file
    if meta.can is not None:
        path = safe_relative(base, meta.can.file, what="can")
        can = analyze_can_file(
            path,
            bitrate_bps=meta.can.bitrate_bps or config.can.bitrate,
            source=meta.can.label,
            sample_interval_s=config.capture.sample_interval_s,
        )
        source_labels["can"] = meta.can.label
        source_kind["can"] = meta.can.kind
        source_files["can"] = meta.can.file
    return build_report(
        meta=config.report,
        captured_at=meta.captured_at,
        mavlink=mavlink,
        can=can,
        source_labels=source_labels,
        source_kind=source_kind,
        config=config,
        warnings=meta.warnings,
        source_files=source_files,
    )

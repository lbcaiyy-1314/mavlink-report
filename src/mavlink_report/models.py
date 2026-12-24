"""Core data models for capture summaries, checks and reports."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ReportMeta:
    title: str = "MAVLink Link Report"
    device: str = ""
    operator: str = ""
    notes: str = ""


@dataclass(slots=True)
class StatusText:
    time_s: float
    severity: int
    severity_name: str
    text: str


@dataclass(slots=True)
class CanIdStat:
    identifier: int
    extended: bool
    count: int
    rate_hz: float
    dlc: int
    sample_data: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": f"0x{self.identifier:X}",
            "extended": self.extended,
            "count": self.count,
            "rate_hz": self.rate_hz,
            "dlc": self.dlc,
            "sample_data": self.sample_data,
        }


@dataclass(slots=True)
class DroneCanNode:
    node_id: int
    health: int
    health_name: str
    mode: int
    mode_name: str
    uptime_s: int
    last_seen_s: float
    online: bool
    vendor_status_code: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "health": self.health,
            "health_name": self.health_name,
            "mode": self.mode,
            "mode_name": self.mode_name,
            "uptime_s": self.uptime_s,
            "last_seen_s": self.last_seen_s,
            "online": self.online,
            "vendor_status_code": self.vendor_status_code,
        }


@dataclass(slots=True)
class DroneCanSummary:
    nodes: list[DroneCanNode] = field(default_factory=list)
    nodes_seen: int = 0
    nodes_online: int = 0
    unhealthy_nodes: int = 0
    decode_errors: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "nodes_seen": self.nodes_seen,
            "nodes_online": self.nodes_online,
            "unhealthy_nodes": self.unhealthy_nodes,
            "decode_errors": self.decode_errors,
            "nodes": [node.to_dict() for node in self.nodes],
        }


@dataclass(slots=True)
class MavlinkSummary:
    source: str = "mavlink"
    dialect: str = "common"
    duration_s: float = 0.0
    message_count: int = 0
    message_rate_hz: float | None = None
    messages_by_type: dict[str, int] = field(default_factory=dict)
    system_count: int = 0
    component_count: int = 0
    primary_system: int | None = None
    primary_component: int | None = None
    vehicle_type: str = ""
    autopilot: str = ""
    system_status: str = ""
    heartbeat_hz: float | None = None
    heartbeat_jitter_ms: float | None = None
    seq_gap_count: int = 0
    seq_loss_pct: float | None = None
    battery_voltage_min_v: float | None = None
    battery_voltage_last_v: float | None = None
    battery_current_max_a: float | None = None
    battery_remaining_min_pct: float | None = None
    cpu_load_max_pct: float | None = None
    sensor_unhealthy_count: int | None = None
    gps_fix_type_min: int | None = None
    gps_satellites_min: int | None = None
    gps_hdop_max: float | None = None
    rc_rssi_min: int | None = None
    radio_rssi_min: int | None = None
    radio_remote_rssi_min: int | None = None
    radio_rxerrors: int | None = None
    statustext_error_count: int = 0
    statustext_warning_count: int = 0
    status_texts: list[StatusText] = field(default_factory=list)
    timeline: list[dict[str, float | int | None]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class CanSummary:
    source: str = "can"
    bitrate_bps: int | None = None
    duration_s: float = 0.0
    frame_count: int = 0
    frame_rate_hz: float | None = None
    unique_ids: int = 0
    error_frame_count: int = 0
    bus_load_pct: float | None = None
    top_ids: list[CanIdStat] = field(default_factory=list)
    timeline: list[dict[str, float | int | None]] = field(default_factory=list)
    dronecan: DroneCanSummary | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class CheckResult:
    metric: str
    label: str
    value: float | None
    unit: str
    section: str
    status: str
    requirement: str
    message: str
    rule: dict[str, float | None] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "label": self.label,
            "value": self.value,
            "unit": self.unit,
            "section": self.section,
            "status": self.status,
            "requirement": self.requirement,
            "message": self.message,
            "rule": self.rule,
        }


@dataclass(slots=True)
class AnalysisReport:
    meta: ReportMeta
    generated_at: str
    captured_at: str
    tool_version: str
    mavlink: MavlinkSummary | None
    can: CanSummary | None
    metrics: dict[str, float]
    checks: list[CheckResult]
    overall: str
    warnings: list[str]
    source_labels: dict[str, str]
    source_kind: dict[str, str]
    source_files: dict[str, str] = field(default_factory=dict)

    def counts(self) -> dict[str, int]:
        counts = {"pass": 0, "warn": 0, "fail": 0, "skip": 0}
        for check in self.checks:
            if check.status in counts:
                counts[check.status] += 1
        counts["total"] = sum(counts.values())
        counts["sources"] = int(self.mavlink is not None) + int(self.can is not None)
        return counts

    def section_checks(self, section: str) -> list[CheckResult]:
        return [check for check in self.checks if check.section == section]

    def to_dict(self) -> dict[str, Any]:
        counts = self.counts()
        data: dict[str, Any] = {
            "schema_version": 1,
            "generated_at": self.generated_at,
            "tool": {"name": "mavlink-report", "version": self.tool_version},
            "report": {
                "title": self.meta.title,
                "device": self.meta.device,
                "operator": self.meta.operator,
                "notes": self.meta.notes,
            },
            "capture": {"captured_at": self.captured_at},
            "overall": self.overall,
            "summary": {
                "sources": counts["sources"],
                "checks": counts["total"],
                "pass": counts["pass"],
                "warn": counts["warn"],
                "fail": counts["fail"],
                "skip": counts["skip"],
            },
            "warnings": self.warnings,
            "metrics": self.metrics,
            "checks": [check.to_dict() for check in self.checks],
            "sources": {
                section: {
                    "label": self.source_labels.get(section),
                    "kind": self.source_kind.get(section),
                    "file": self.source_files.get(section),
                }
                for section in ("mavlink", "can")
                if (section == "mavlink" and self.mavlink is not None)
                or (section == "can" and self.can is not None)
            },
        }
        if self.mavlink is not None:
            data["mavlink"] = _mavlink_to_dict(self.mavlink)
        if self.can is not None:
            data["can"] = _can_to_dict(self.can)
        return data


def _mavlink_to_dict(summary: MavlinkSummary) -> dict[str, Any]:
    return {
        "source": summary.source,
        "dialect": summary.dialect,
        "duration_s": summary.duration_s,
        "message_count": summary.message_count,
        "message_rate_hz": summary.message_rate_hz,
        "messages_by_type": summary.messages_by_type,
        "system_count": summary.system_count,
        "component_count": summary.component_count,
        "primary_system": summary.primary_system,
        "primary_component": summary.primary_component,
        "vehicle_type": summary.vehicle_type,
        "autopilot": summary.autopilot,
        "system_status": summary.system_status,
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
        "status_texts": [
            {
                "time_s": item.time_s,
                "severity": item.severity,
                "severity_name": item.severity_name,
                "text": item.text,
            }
            for item in summary.status_texts
        ],
        "warnings": summary.warnings,
    }


def _can_to_dict(summary: CanSummary) -> dict[str, Any]:
    return {
        "source": summary.source,
        "bitrate_bps": summary.bitrate_bps,
        "duration_s": summary.duration_s,
        "frame_count": summary.frame_count,
        "frame_rate_hz": summary.frame_rate_hz,
        "unique_ids": summary.unique_ids,
        "error_frame_count": summary.error_frame_count,
        "bus_load_pct": summary.bus_load_pct,
        "top_ids": [item.to_dict() for item in summary.top_ids],
        "dronecan": summary.dronecan.to_dict() if summary.dronecan else None,
        "warnings": summary.warnings,
    }

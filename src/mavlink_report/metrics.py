"""Metric registry and formatting helpers."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MetricDef:
    key: str
    label: str
    unit: str
    digits: int
    section: str


METRICS: dict[str, MetricDef] = {
    "message_count": MetricDef("message_count", "消息总数", "条", 0, "mavlink"),
    "message_rate_hz": MetricDef("message_rate_hz", "消息频率", "Hz", 2, "mavlink"),
    "system_count": MetricDef("system_count", "系统数", "个", 0, "mavlink"),
    "component_count": MetricDef("component_count", "组件数", "个", 0, "mavlink"),
    "heartbeat_hz": MetricDef("heartbeat_hz", "心跳频率", "Hz", 3, "mavlink"),
    "heartbeat_jitter_ms": MetricDef(
        "heartbeat_jitter_ms", "心跳抖动 (σ)", "ms", 2, "mavlink"
    ),
    "seq_gap_count": MetricDef("seq_gap_count", "序号缺口", "个", 0, "mavlink"),
    "seq_loss_pct": MetricDef("seq_loss_pct", "估计消息丢失率", "%", 2, "mavlink"),
    "battery_voltage_min_v": MetricDef(
        "battery_voltage_min_v", "最低电池电压", "V", 2, "mavlink"
    ),
    "battery_voltage_last_v": MetricDef(
        "battery_voltage_last_v", "末尾电池电压", "V", 2, "mavlink"
    ),
    "battery_current_max_a": MetricDef(
        "battery_current_max_a", "最大电池电流", "A", 2, "mavlink"
    ),
    "battery_remaining_min_pct": MetricDef(
        "battery_remaining_min_pct", "最低剩余电量", "%", 1, "mavlink"
    ),
    "cpu_load_max_pct": MetricDef(
        "cpu_load_max_pct", "最大 CPU 负载", "%", 1, "mavlink"
    ),
    "sensor_unhealthy_count": MetricDef(
        "sensor_unhealthy_count", "不健康传感器数（最大）", "个", 0, "mavlink"
    ),
    "gps_fix_type_min": MetricDef(
        "gps_fix_type_min", "最低 GPS Fix 类型", "", 0, "mavlink"
    ),
    "gps_satellites_min": MetricDef(
        "gps_satellites_min", "最少卫星数", "颗", 0, "mavlink"
    ),
    "gps_hdop_max": MetricDef("gps_hdop_max", "最大 HDOP", "", 2, "mavlink"),
    "rc_rssi_min": MetricDef("rc_rssi_min", "最低 RC RSSI", "", 0, "mavlink"),
    "radio_rssi_min": MetricDef(
        "radio_rssi_min", "最低电台 RSSI", "", 0, "mavlink"
    ),
    "radio_remote_rssi_min": MetricDef(
        "radio_remote_rssi_min", "最低远端 RSSI", "", 0, "mavlink"
    ),
    "radio_rxerrors": MetricDef(
        "radio_rxerrors", "电台接收错误", "次", 0, "mavlink"
    ),
    "statustext_error_count": MetricDef(
        "statustext_error_count", "错误级状态文本", "条", 0, "mavlink"
    ),
    "statustext_warning_count": MetricDef(
        "statustext_warning_count", "警告级状态文本", "条", 0, "mavlink"
    ),
    "can_frame_count": MetricDef("can_frame_count", "CAN 帧数", "帧", 0, "can"),
    "can_frame_rate_hz": MetricDef(
        "can_frame_rate_hz", "CAN 帧率", "帧/s", 1, "can"
    ),
    "can_unique_ids": MetricDef("can_unique_ids", "CAN ID 数量", "个", 0, "can"),
    "can_error_frames": MetricDef(
        "can_error_frames", "CAN 错误帧", "帧", 0, "can"
    ),
    "can_bus_load_pct": MetricDef(
        "can_bus_load_pct", "估算 CAN 负载", "%", 1, "can"
    ),
    "dronecan_nodes_seen": MetricDef(
        "dronecan_nodes_seen", "DroneCAN 节点总数", "个", 0, "can"
    ),
    "dronecan_nodes_online": MetricDef(
        "dronecan_nodes_online", "DroneCAN 在线节点", "个", 0, "can"
    ),
    "dronecan_unhealthy_nodes": MetricDef(
        "dronecan_unhealthy_nodes", "DroneCAN 异常节点", "个", 0, "can"
    ),
    "dronecan_decode_errors": MetricDef(
        "dronecan_decode_errors", "DroneCAN 解码错误", "次", 0, "can"
    ),
}


def format_metric(key: str, value: float | int | None) -> str:
    """Format a metric with its unit, e.g. ``12.34 V``."""
    if value is None:
        return "—"
    definition = METRICS[key]
    return f"{value:.{definition.digits}f} {definition.unit}".rstrip()


def format_number(key: str, value: float) -> str:
    """Format a threshold number without a unit."""
    definition = METRICS[key]
    return f"{value:.{definition.digits}f}"

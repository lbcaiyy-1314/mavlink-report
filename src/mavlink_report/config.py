"""YAML configuration loading and validation."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError
from .metrics import METRICS
from .models import ReportMeta

SCHEMA_VERSION = 1
MAVLINK = "mavlink"
CAN = "can"


def _expect_mapping(value: Any, where: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"{where} 必须是 YAML 映射（键: 值）")
    return value


def _reject_unknown(mapping: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        raise ConfigError(f"{where} 包含未知字段: {', '.join(unknown)}")


def _as_text(value: Any, where: str) -> str:
    if not isinstance(value, str):
        raise ConfigError(f"{where} 必须是字符串")
    return value.strip()


def _as_number(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{where} 必须是数字")
    number = float(value)
    if not math.isfinite(number):
        raise ConfigError(f"{where} 必须是有限数字")
    return number


def _as_int(value: Any, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{where} 必须是整数")
    return value


@dataclass(slots=True)
class CheckRule:
    metric: str
    min: float | None = None
    max: float | None = None
    warn_min: float | None = None
    warn_max: float | None = None
    label: str | None = None

    def bounds(self) -> dict[str, float | None]:
        return {
            "min": self.min,
            "max": self.max,
            "warn_min": self.warn_min,
            "warn_max": self.warn_max,
        }


@dataclass(slots=True)
class CaptureConfig:
    duration_s: float = 10.0
    sample_interval_s: float = 1.0


@dataclass(slots=True)
class MavlinkConfig:
    connection: str = ""
    dialect: str = "common"


@dataclass(slots=True)
class CanConfig:
    interface: str = "socketcan"
    channel: str = ""
    bitrate: int = 1_000_000
    log: str = ""


@dataclass(slots=True)
class AppConfig:
    report: ReportMeta = field(default_factory=ReportMeta)
    capture: CaptureConfig = field(default_factory=CaptureConfig)
    mavlink: MavlinkConfig = field(default_factory=MavlinkConfig)
    can: CanConfig = field(default_factory=CanConfig)
    checks: dict[str, CheckRule] = field(default_factory=dict)
    schema_version: int = SCHEMA_VERSION
    source_path: str | None = None

    def mavlink_enabled(self) -> bool:
        return bool(self.mavlink.connection)

    def can_log_enabled(self) -> bool:
        return bool(self.can.log)

    def can_live_enabled(self) -> bool:
        return bool(self.can.channel) and not self.can.log

    def can_enabled(self) -> bool:
        return self.can_log_enabled() or self.can_live_enabled()

    def active_sections(self) -> list[str]:
        sections: list[str] = []
        if self.mavlink_enabled():
            sections.append(MAVLINK)
        if self.can_enabled():
            sections.append(CAN)
        return sections

    def warnings(self) -> list[str]:
        warnings: list[str] = []
        if not self.mavlink_enabled() and not self.can_enabled():
            warnings.append(
                "未配置 MAVLink 或 CAN 数据源；capture 时需要通过配置或命令行提供"
            )
        if self.can.log and self.can.channel:
            warnings.append("can.log 已设置，将忽略 can.interface/can.channel 的实时采集")
        if not self.checks:
            warnings.append("没有配置 checks，报告只包含原始指标和图表")
        return warnings


def _parse_check_rule(metric: str, raw_rule: Any, where: str) -> CheckRule:
    if metric not in METRICS:
        known = ", ".join(sorted(METRICS))
        raise ConfigError(f"{where}: 未知指标 {metric!r}。可用指标: {known}")
    rule = _expect_mapping(raw_rule, where)
    _reject_unknown(rule, {"min", "max", "warn_min", "warn_max", "label"}, where)

    bounds: dict[str, float | None] = {}
    for key in ("min", "max", "warn_min", "warn_max"):
        if key in rule and rule[key] is not None:
            bounds[key] = _as_number(rule[key], f"{where}.{key}")
        else:
            bounds[key] = None
    label = None
    if "label" in rule and rule["label"] is not None:
        label = _as_text(rule["label"], f"{where}.label")
        if not label:
            raise ConfigError(f"{where}.label 不能为空")
    check = CheckRule(metric=metric, label=label, **bounds)
    if all(bounds[key] is None for key in bounds):
        raise ConfigError(f"{where}: 至少需要 min / max / warn_min / warn_max 之一")
    if check.min is not None and check.max is not None and check.min > check.max:
        raise ConfigError(f"{where}: min 不能大于 max")
    if check.warn_min is not None and check.warn_max is not None:
        if check.warn_min > check.warn_max:
            raise ConfigError(f"{where}: warn_min 不能大于 warn_max")
    if check.min is not None and check.warn_min is not None and check.warn_min < check.min:
        raise ConfigError(f"{where}: warn_min 不能小于 min")
    if check.max is not None and check.warn_max is not None and check.warn_max > check.max:
        raise ConfigError(f"{where}: warn_max 不能大于 max")
    if check.min is not None and check.warn_max is not None and check.warn_max < check.min:
        raise ConfigError(f"{where}: warn_max 不能小于 min")
    if check.max is not None and check.warn_min is not None and check.warn_min > check.max:
        raise ConfigError(f"{where}: warn_min 不能大于 max")
    return check


def parse_config(raw: Any, *, source_path: str | None = None) -> AppConfig:
    data = _expect_mapping(raw, "配置文件")
    _reject_unknown(
        data,
        {"schema_version", "report", "capture", "mavlink", "can", "checks"},
        "配置文件",
    )
    schema_version = data.get("schema_version", SCHEMA_VERSION)
    if schema_version != SCHEMA_VERSION:
        raise ConfigError(
            f"schema_version 仅支持 {SCHEMA_VERSION}，当前为 {schema_version!r}"
        )

    report_data = _expect_mapping(data.get("report"), "report")
    _reject_unknown(report_data, {"title", "device", "operator", "notes"}, "report")
    report = ReportMeta(
        title=(
            _as_text(report_data["title"], "report.title")
            if "title" in report_data
            else "MAVLink Link Report"
        ),
        device=_as_text(report_data.get("device", ""), "report.device"),
        operator=_as_text(report_data.get("operator", ""), "report.operator"),
        notes=_as_text(report_data.get("notes", ""), "report.notes"),
    )
    if not report.title:
        raise ConfigError("report.title 不能为空")

    capture_data = _expect_mapping(data.get("capture"), "capture")
    _reject_unknown(capture_data, {"duration_s", "sample_interval_s"}, "capture")
    capture = CaptureConfig(
        duration_s=_as_number(capture_data.get("duration_s", 10.0), "capture.duration_s"),
        sample_interval_s=_as_number(
            capture_data.get("sample_interval_s", 1.0), "capture.sample_interval_s"
        ),
    )
    if capture.duration_s <= 0:
        raise ConfigError("capture.duration_s 必须大于 0")
    if capture.sample_interval_s <= 0:
        raise ConfigError("capture.sample_interval_s 必须大于 0")

    mavlink_data = _expect_mapping(data.get("mavlink"), "mavlink")
    _reject_unknown(mavlink_data, {"connection", "dialect"}, "mavlink")
    mavlink = MavlinkConfig(
        connection=_as_text(
            mavlink_data.get("connection", ""), "mavlink.connection"
        ),
        dialect=_as_text(mavlink_data.get("dialect", "common"), "mavlink.dialect"),
    )
    if not mavlink.dialect:
        raise ConfigError("mavlink.dialect 不能为空")

    can_data = _expect_mapping(data.get("can"), "can")
    _reject_unknown(can_data, {"interface", "channel", "bitrate", "log"}, "can")
    can = CanConfig(
        interface=_as_text(can_data.get("interface", "socketcan"), "can.interface"),
        channel=_as_text(can_data.get("channel", ""), "can.channel"),
        bitrate=_as_int(can_data.get("bitrate", 1_000_000), "can.bitrate"),
        log=_as_text(can_data.get("log", ""), "can.log"),
    )
    if can.bitrate <= 0:
        raise ConfigError("can.bitrate 必须大于 0")
    if not can.interface:
        raise ConfigError("can.interface 不能为空")

    check_data = _expect_mapping(data.get("checks"), "checks")
    checks = {
        metric: _parse_check_rule(metric, rule, f"checks.{metric}")
        for metric, rule in check_data.items()
    }

    return AppConfig(
        report=report,
        capture=capture,
        mavlink=mavlink,
        can=can,
        checks=checks,
        schema_version=SCHEMA_VERSION,
        source_path=source_path,
    )


def load_config(path: str | Path) -> AppConfig:
    config_path = Path(path).expanduser()
    try:
        text = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"无法读取配置文件 {config_path}: {exc}") from exc
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"YAML 解析失败 {config_path}: {exc}") from exc
    if raw is None:
        raise ConfigError(f"配置文件为空: {config_path}")
    return parse_config(raw, source_path=str(config_path.resolve()))


def load_builtin_config(name: str) -> AppConfig:
    resource = Path(__file__).parent / "resources" / f"{name}.yaml"
    return load_config(resource)

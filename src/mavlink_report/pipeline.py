"""Capture files and live sources into a self-contained bundle."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .can_collector import record_can_live
from .config import AppConfig
from .demo import generate_demo_files
from .errors import CaptureError, ConfigError
from .mavlink_collector import record_mavlink_live
from .storage import BundleMeta, SourceMeta, now_iso, save_bundle_meta

MAVLINK_RAW_NAME = "mavlink.tlog"
CAN_RAW_NAME = "can.log"


def _is_tlog_file(spec: str) -> bool:
    path = Path(spec).expanduser()
    if path.is_file():
        if path.suffix.lower() != ".tlog":
            raise CaptureError(f"MAVLink 文件目前只支持 .tlog：{path}")
        return True
    if spec.lower().endswith(".tlog"):
        raise CaptureError(f"找不到 MAVLink 日志文件: {path}")
    return False

def _copy_file(source: Path, target: Path, what: str) -> None:
    if not source.is_file():
        raise CaptureError(f"找不到{what}文件: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() != target.resolve():
        shutil.copy2(source, target)


def _capture_mavlink(config: AppConfig, out: Path, label: str | None = None) -> SourceMeta:
    spec = config.mavlink.connection.strip()
    if not spec:
        raise ConfigError("未配置 MAVLink 数据源")
    target = out / MAVLINK_RAW_NAME
    if _is_tlog_file(spec):
        source = Path(spec).expanduser()
        _copy_file(source, target, " MAVLink 日志")
        return SourceMeta(
            label=label or str(spec),
            kind="file",
            file=MAVLINK_RAW_NAME,
            dialect=config.mavlink.dialect,
        )
    record_mavlink_live(
        spec,
        config.mavlink.dialect,
        config.capture.duration_s,
        target,
    )
    return SourceMeta(
        label=label or spec,
        kind="live",
        file=MAVLINK_RAW_NAME,
        dialect=config.mavlink.dialect,
    )


def _capture_can(config: AppConfig, out: Path, label: str | None = None) -> SourceMeta:
    if config.can.log:
        source = Path(config.can.log).expanduser()
        target = out / CAN_RAW_NAME
        _copy_file(source, target, " CAN 日志")
        return SourceMeta(
            label=label or str(source),
            kind="file",
            file=CAN_RAW_NAME,
            bitrate_bps=config.can.bitrate,
        )
    if not config.can.channel:
        raise ConfigError("未配置 CAN 通道")
    target = out / CAN_RAW_NAME
    record_can_live(
        config.can.interface,
        config.can.channel,
        config.can.bitrate,
        config.capture.duration_s,
        target,
    )
    return SourceMeta(
        label=label or f"{config.can.interface}:{config.can.channel}",
        kind="live",
        file=CAN_RAW_NAME,
        bitrate_bps=config.can.bitrate,
    )


def capture_bundle(config: AppConfig, out_dir: str | Path) -> BundleMeta:
    """Capture configured sources into ``out_dir`` and write ``capture.json``."""
    out = Path(out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    sources = config.active_sections()
    if not sources:
        raise ConfigError(
            "没有可用的数据源。请在配置中设置 mavlink.connection，"
            "或设置 can.log / can.channel（或在命令行使用 --mavlink / --can-*）。"
        )
    tasks: list[tuple[str, Callable[[], SourceMeta]]] = []
    if "mavlink" in sources:
        tasks.append(("mavlink", lambda: _capture_mavlink(config, out)))
    if "can" in sources:
        tasks.append(("can", lambda: _capture_can(config, out)))

    results: dict[str, SourceMeta] = {}
    if len(tasks) == 1:
        name, task = tasks[0]
        results[name] = task()
    else:
        with ThreadPoolExecutor(max_workers=len(tasks)) as executor:
            futures = {
                executor.submit(task): name
                for name, task in tasks
            }
            for future, name in futures.items():
                results[name] = future.result()

    mavlink_meta = results.get("mavlink")
    can_meta = results.get("can")
    meta = BundleMeta(
        captured_at=now_iso(),
        mavlink=mavlink_meta,
        can=can_meta,
        warnings=list(config.warnings()),
    )
    save_bundle_meta(meta, out)
    return meta


def demo_bundle(config: AppConfig, out_dir: str | Path) -> BundleMeta:
    """Generate deterministic mock logs directly into ``out_dir``."""
    out = Path(out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    generate_demo_files(out)
    meta = BundleMeta(
        captured_at=now_iso(),
        mavlink=SourceMeta(
            label="内置模拟 MAVLink 遥测",
            kind="demo",
            file=MAVLINK_RAW_NAME,
            dialect=config.mavlink.dialect,
        ),
        can=SourceMeta(
            label="内置模拟 CAN / DroneCAN",
            kind="demo",
            file=CAN_RAW_NAME,
            bitrate_bps=config.can.bitrate,
        ),
        warnings=[],
    )
    save_bundle_meta(meta, out)
    return meta

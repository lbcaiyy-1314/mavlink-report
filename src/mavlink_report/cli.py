"""Command-line interface for mavlink-report."""

from __future__ import annotations

import argparse
import importlib.util
import os
import platform
import re
import sys
from datetime import datetime
from importlib import metadata, resources
from pathlib import Path

from . import __version__
from .analysis import analyze_bundle
from .config import AppConfig, load_builtin_config, load_config
from .errors import ConfigError, MavlinkReportError
from .models import AnalysisReport
from .pipeline import capture_bundle, demo_bundle
from .report import write_report_files
from .storage import copy_bundle

STATUS_CLI = {
    "pass": "PASS",
    "warn": "WARN",
    "fail": "FAIL",
    "skip": "SKIP",
    "info": "INFO",
}
SECTION_NAMES = {"mavlink": "MAVLink", "can": "CAN"}


def _default_run_dir(config: AppConfig) -> Path:
    label = config.report.device or config.report.title or "mavlink"
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", label).strip("-.-").lower()
    if not slug:
        slug = "mavlink"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return Path("reports") / f"{slug}-{stamp}"


def _print_config_warnings(config: AppConfig) -> None:
    for warning in config.warnings():
        print(f"提示: {warning}", file=sys.stderr)


def _apply_capture_overrides(config: AppConfig, args: argparse.Namespace) -> None:
    if args.mavlink is not None:
        config.mavlink.connection = args.mavlink.strip()
    if args.duration is not None:
        if args.duration <= 0:
            raise ConfigError("--duration 必须大于 0")
        config.capture.duration_s = args.duration
    can_live_flags = (
        args.can_interface is not None
        or args.can_channel is not None
        or args.can_bitrate is not None
    )
    if args.can_log is not None and can_live_flags:
        raise ConfigError(
            "--can-log 不能与 --can-interface / --can-channel / --can-bitrate 同时使用"
        )
    if args.can_log is not None:
        config.can.log = args.can_log.strip()
        config.can.channel = ""
    elif can_live_flags:
        config.can.log = ""
        if args.can_interface is not None:
            config.can.interface = args.can_interface.strip()
        if args.can_channel is not None:
            config.can.channel = args.can_channel.strip()
        if args.can_bitrate is not None:
            if args.can_bitrate <= 0:
                raise ConfigError("--can-bitrate 必须大于 0")
            config.can.bitrate = args.can_bitrate
    if not config.mavlink_enabled() and not config.can_enabled():
        raise ConfigError("至少需要配置一个数据源（MAVLink 或 CAN）")


def _print_report_summary(
    report: AnalysisReport,
    files: dict[str, Path],
    capture_path: Path,
) -> None:
    counts = report.counts()
    print("")
    print("采集结果")
    sections = [
        SECTION_NAMES[section]
        for section in ("mavlink", "can")
        if (section == "mavlink" and report.mavlink is not None)
        or (section == "can" and report.can is not None)
    ]
    print(f"  数据源  : {', '.join(sections) or '—'}")
    if report.mavlink is not None:
        line = (
            f"  MAVLink : {report.mavlink.message_count} 条消息 · "
            f"{report.mavlink.duration_s:.2f} s"
        )
        if report.mavlink.heartbeat_hz is not None:
            line += f" · 心跳 {report.mavlink.heartbeat_hz:.2f} Hz"
        print(line)
    if report.can is not None:
        print(
            f"  CAN     : {report.can.frame_count} 帧 · "
            f"{report.can.duration_s:.2f} s · {report.can.unique_ids} 个 ID"
        )
    print(
        f"  总体    : {STATUS_CLI.get(report.overall, report.overall.upper())}  "
        f"({counts['fail']} fail, {counts['warn']} warn, "
        f"{counts['pass']} pass, {counts['skip']} skip)"
    )
    print(f"  HTML    : {files['html']}")
    print(f"  Markdown: {files['markdown']}")
    print(f"  JSON    : {files['json']}")
    print(f"  原始采集: {capture_path}")
    for warning in report.warnings:
        print(f"  提示    : {warning}", file=sys.stderr)


def _quality_gate(report: AnalysisReport, fail_on: str) -> int:
    if fail_on == "fail" and report.overall == "fail":
        print("质量门禁未通过：存在 FAIL 项", file=sys.stderr)
        return 2
    if fail_on == "warn" and report.overall in {"fail", "warn"}:
        print("质量门禁未通过：存在 WARN/FAIL 项", file=sys.stderr)
        return 2
    return 0


def _run_analysis(config: AppConfig, out_dir: Path, fail_on: str) -> int:
    report = analyze_bundle(out_dir, config)
    files = write_report_files(report, out_dir)
    _print_report_summary(report, files, out_dir / "capture.json")
    return _quality_gate(report, fail_on)


def cmd_demo(args: argparse.Namespace) -> int:
    config = load_config(args.config) if args.config else load_builtin_config("demo")
    out = Path(args.out).expanduser()
    print("正在生成模拟 MAVLink/CAN 数据并分析…", file=sys.stderr)
    demo_bundle(config, out)
    return _run_analysis(config, out, args.fail_on)


def cmd_capture(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    _apply_capture_overrides(config, args)
    _print_config_warnings(config)
    out = Path(args.out).expanduser() if args.out else _default_run_dir(config)
    print("正在采集，请稍候…", file=sys.stderr)
    capture_bundle(config, out)
    return _run_analysis(config, out, args.fail_on)


def cmd_analyze(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    input_dir = Path(args.input).expanduser().resolve()
    out = Path(args.out).expanduser().resolve() if args.out else input_dir
    if input_dir != out:
        copy_bundle(input_dir, out)
    return _run_analysis(config, out, args.fail_on)


def cmd_validate_config(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    print(f"配置有效: {Path(args.config).expanduser()}")
    print(f"  标题: {config.report.title}")
    sources = []
    if config.mavlink_enabled():
        sources.append(f"MAVLink ({config.mavlink.connection})")
    if config.can_log_enabled():
        sources.append(f"CAN log ({config.can.log})")
    elif config.can_live_enabled():
        sources.append(f"CAN ({config.can.interface}:{config.can.channel})")
    print(f"  数据源: {'; '.join(sources) if sources else '未配置'}")
    print(f"  检查项: {len(config.checks)}")
    for warning in config.warnings():
        print(f"  提示: {warning}")
    return 0


def cmd_init_config(args: argparse.Namespace) -> int:
    target = Path(args.out).expanduser()
    if target.exists() and not args.force:
        raise ConfigError(f"文件已存在: {target}。如需覆盖请添加 --force")
    source = (
        resources.files("mavlink_report")
        .joinpath("resources/example.yaml")
        .read_text(encoding="utf-8")
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8")
    print(f"已写入示例配置: {target}")
    print(f"  mavlink-report validate-config {target}")
    print(f"  mavlink-report capture --config {target}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    print(f"mavlink-report {__version__}")
    print(f"Python {platform.python_version()} · {platform.platform()}")
    packages = [
        ("pymavlink", "pymavlink"),
        ("python-can", "can"),
        ("pyserial", "serial"),
        ("dronecan", "dronecan"),
        ("PyYAML", "yaml"),
    ]
    for distribution, module in packages:
        if importlib.util.find_spec(module) is None:
            print(f"  {distribution:<10} 未安装")
            continue
        try:
            version = metadata.version(distribution)
        except metadata.PackageNotFoundError:
            version = "已安装（版本未知）"
        print(f"  {distribution:<10} {version}")

    try:
        from serial.tools import list_ports

        ports = list(list_ports.comports())
        if ports:
            print("串口设备:")
            for port in ports:
                print(f"  - {port.device}  {port.description}")
        else:
            print("串口设备: 未发现（可用 pymavlink 的 serial:/dev/ttyUSB0:57600 指定）")
    except Exception as exc:
        print(f"串口检测失败: {exc}")

    try:
        interfaces = sorted(
            name
            for name in os.listdir("/sys/class/net")
            if name.startswith(("can", "vcan"))
        )
        if interfaces:
            print("CAN 网络接口:")
            for name in interfaces:
                print(f"  - {name}")
        else:
            print("CAN 网络接口: 未发现（可使用 socketcan:can0、slcan:/dev/ttyACM0 等）")
    except OSError:
        print("CAN 网络接口: /sys/class/net 不可用")
    print("驱动状态：MAVLink/CAN 离线解析已测试；实时采集接口按 pymavlink/python-can 标准实现，")
    print("          真机使用前请先做一次短时采集并与 QGroundControl/总线分析工具核对。")
    return 0


def cmd_version(args: argparse.Namespace) -> int:
    print(f"mavlink-report {__version__}")
    return 0


def _add_fail_on(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--fail-on",
        choices=("none", "fail", "warn"),
        default="none",
        help="quality gate: exit with code 2 on FAIL (fail) or WARN/FAIL (warn)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mavlink-report",
        description=(
            "Capture MAVLink and CAN telemetry, check YAML thresholds and generate "
            "self-contained link health reports."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"mavlink-report {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    demo = subparsers.add_parser(
        "demo",
        help="run the built-in mock capture and produce a demo report",
    )
    demo.add_argument("--config", help="custom simulation/check config (optional)")
    demo.add_argument("--out", default="reports/demo", help="output directory")
    _add_fail_on(demo)
    demo.set_defaults(func=cmd_demo)

    capture = subparsers.add_parser(
        "capture",
        help="capture live/offline sources and generate a report",
    )
    capture.add_argument("--config", required=True, help="YAML configuration file")
    capture.add_argument("--out", help="output directory")
    capture.add_argument(
        "--mavlink",
        help="MAVLink source: serial:/dev/ttyUSB0:57600, udpin:0.0.0.0:14550, or file.tlog",
    )
    capture.add_argument("--duration", type=float, help="live capture duration in seconds")
    capture.add_argument("--can-log", help="offline candump-compatible CAN log")
    capture.add_argument("--can-interface", help="python-can interface, e.g. socketcan")
    capture.add_argument("--can-channel", help="python-can channel, e.g. can0")
    capture.add_argument("--can-bitrate", type=int, help="CAN bitrate in bit/s")
    _add_fail_on(capture)
    capture.set_defaults(func=cmd_capture)

    analyze = subparsers.add_parser(
        "analyze",
        help="re-analyze a capture bundle with a new configuration",
    )
    analyze.add_argument("--config", required=True, help="YAML configuration file")
    analyze.add_argument("--input", required=True, help="capture directory")
    analyze.add_argument("--out", help="output directory (defaults to --input)")
    _add_fail_on(analyze)
    analyze.set_defaults(func=cmd_analyze)

    validate = subparsers.add_parser(
        "validate-config",
        help="validate a YAML configuration without capturing",
    )
    validate.add_argument("config")
    validate.set_defaults(func=cmd_validate_config)

    init_config = subparsers.add_parser(
        "init-config",
        help="write the example configuration",
    )
    init_config.add_argument(
        "--out",
        default="mavlink-report.yaml",
        help="destination file (default: mavlink-report.yaml)",
    )
    init_config.add_argument("--force", action="store_true", help="overwrite")
    init_config.set_defaults(func=cmd_init_config)

    doctor = subparsers.add_parser(
        "doctor",
        help="show environment, serial/CAN interfaces and dependency versions",
    )
    doctor.set_defaults(func=cmd_doctor)

    version = subparsers.add_parser("version", help="print the tool version")
    version.set_defaults(func=cmd_version)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    try:
        return int(args.func(args))
    except MavlinkReportError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已中断", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path

from mavlink_report.cli import main
from mavlink_report.demo import generate_demo_files

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _demo_config_text() -> str:
    return (
        resources.files("mavlink_report")
        .joinpath("resources/demo.yaml")
        .read_text(encoding="utf-8")
    )


def _relaxed_demo_config(path: Path) -> Path:
    text = _demo_config_text()
    text = text.replace(
        "    max: 5.0\n    warn_max: 0.5\n",
        "    max: 5.0\n    warn_max: 5.0\n",
    )
    text = text.replace(
        "  dronecan_unhealthy_nodes:\n    max: 0\n",
        "  dronecan_unhealthy_nodes:\n    max: 1\n",
    )
    path.write_text(text, encoding="utf-8")
    return path


def test_demo_command_and_quality_gate(tmp_path: Path, capsys) -> None:
    out = tmp_path / "demo"
    assert main(["demo", "--out", str(out)]) == 0
    captured = capsys.readouterr()
    assert "HTML" in captured.out
    assert "总体" in captured.out
    for name in ("report.html", "report.md", "report.json", "capture.json", "mavlink.tlog", "can.log"):
        assert (out / name).is_file(), name
    assert "正在生成" in captured.err

    assert main(["demo", "--out", str(out), "--fail-on", "fail"]) == 2
    captured = capsys.readouterr()
    assert "质量门禁未通过" in captured.err
    assert main(["demo", "--out", str(out), "--fail-on", "warn"]) == 2


def test_analyze_copies_bundle_and_respects_gate(tmp_path: Path, capsys) -> None:
    source = tmp_path / "demo"
    assert main(["demo", "--out", str(source)]) == 0
    capsys.readouterr()
    config = _relaxed_demo_config(tmp_path / "relaxed.yaml")
    target = tmp_path / "relaxed-report"
    assert (
        main(
            [
                "analyze",
                "--config",
                str(config),
                "--input",
                str(source),
                "--out",
                str(target),
                "--fail-on",
                "fail",
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    assert "总体" in captured.out
    assert "PASS" in captured.out
    assert (target / "capture.json").is_file()
    assert (target / "mavlink.tlog").is_file()
    assert (target / "can.log").is_file()
    assert (target / "report.html").is_file()
    payload = json.loads((target / "report.json").read_text(encoding="utf-8"))
    assert payload["overall"] == "pass"


def test_capture_from_files(tmp_path: Path, capsys) -> None:
    sources = tmp_path / "sources"
    tlog, can_log = generate_demo_files(sources)
    out = tmp_path / "captured"
    assert (
        main(
            [
                "capture",
                "--config",
                str(PROJECT_ROOT / "configs" / "demo.yaml"),
                "--out",
                str(out),
                "--mavlink",
                str(tlog),
                "--can-log",
                str(can_log),
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    assert "数据源" in captured.out
    meta = json.loads((out / "capture.json").read_text(encoding="utf-8"))
    assert meta["mavlink"]["kind"] == "file"
    assert meta["mavlink"]["file"] == "mavlink.tlog"
    assert meta["can"]["kind"] == "file"
    assert meta["can"]["bitrate_bps"] == 1_000_000
    assert (out / "mavlink.tlog").read_bytes() == tlog.read_bytes()
    assert (out / "can.log").read_bytes() == can_log.read_bytes()
    payload = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert payload["overall"] == "fail"


def test_capture_mavlink_only_with_example_config(tmp_path: Path, capsys) -> None:
    sources = tmp_path / "sources"
    tlog, _ = generate_demo_files(sources)
    out = tmp_path / "captured"
    assert (
        main(
            [
                "capture",
                "--config",
                str(PROJECT_ROOT / "configs" / "example.yaml"),
                "--out",
                str(out),
                "--mavlink",
                str(tlog),
            ]
        )
        == 0
    )
    capsys.readouterr()
    meta = json.loads((out / "capture.json").read_text(encoding="utf-8"))
    assert meta["mavlink"]["kind"] == "file"
    assert meta["can"] is None
    payload = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert "mavlink" in payload
    assert "can" not in payload
    assert {check["section"] for check in payload["checks"]} == {"mavlink"}
    assert payload["overall"] == "fail"  # seq loss 2.41% > 1.0%


def test_capture_argument_errors(tmp_path: Path, capsys) -> None:
    out = tmp_path / "out"
    config = PROJECT_ROOT / "configs" / "demo.yaml"
    assert (
        main(
            [
                "capture",
                "--config",
                str(config),
                "--out",
                str(out),
                "--mavlink",
                str(tmp_path / "missing.tlog"),
            ]
        )
        == 1
    )
    assert "找不到" in capsys.readouterr().err

    assert (
        main(
            [
                "capture",
                "--config",
                str(config),
                "--out",
                str(out),
                "--can-log",
                "a.log",
                "--can-channel",
                "can0",
            ]
        )
        == 1
    )
    assert "不能与" in capsys.readouterr().err

    assert main(["capture", "--config", str(config), "--out", str(out)]) == 1
    assert "数据源" in capsys.readouterr().err


def test_validate_init_and_version(tmp_path: Path, capsys) -> None:
    example = PROJECT_ROOT / "configs" / "example.yaml"
    assert main(["validate-config", str(example)]) == 0
    captured = capsys.readouterr()
    assert "配置有效" in captured.out
    assert "检查项: 13" in captured.out

    target = tmp_path / "my.yaml"
    assert main(["init-config", "--out", str(target)]) == 0
    assert target.read_text(encoding="utf-8") == (
        resources.files("mavlink_report")
        .joinpath("resources/example.yaml")
        .read_text(encoding="utf-8")
    )
    assert main(["init-config", "--out", str(target)]) == 1
    assert main(["init-config", "--out", str(target), "--force"]) == 0
    assert main(["version"]) == 0
    assert "mavlink-report" in capsys.readouterr().out


def test_validate_invalid_config_exit_code(tmp_path: Path, capsys) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("schema_version: 1\nchecks:\n  no_such_metric:\n    max: 1\n", encoding="utf-8")
    assert main(["validate-config", str(bad)]) == 1
    assert "未知指标" in capsys.readouterr().err


def test_doctor_and_help(capsys) -> None:
    assert main(["doctor"]) == 0
    output = capsys.readouterr().out
    assert "mavlink-report" in output
    assert "pymavlink" in output
    assert "CAN" in output
    assert main([]) == 0
    assert "usage:" in capsys.readouterr().out

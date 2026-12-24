from __future__ import annotations

from importlib import resources
from pathlib import Path

import pytest

from mavlink_report.config import ConfigError, load_builtin_config, load_config, parse_config


def _minimal(**mavlink: object) -> dict:
    return {
        "report": {"title": "Test"},
        "mavlink": {"connection": "serial:/dev/ttyUSB0:57600", **mavlink},
        "checks": {"heartbeat_hz": {"min": 0.5, "max": 2.0}},
    }


def test_builtin_demo_config() -> None:
    config = load_builtin_config("demo")
    assert config.report.title == "MAVLink / DroneCAN 链路巡检"
    assert len(config.checks) == 15
    assert not config.mavlink_enabled()
    assert not config.can_enabled()
    assert any("数据源" in warning for warning in config.warnings())


def test_builtin_example_config() -> None:
    config = load_builtin_config("example")
    assert config.mavlink_enabled()
    assert not config.can_enabled()
    assert config.mavlink.dialect == "common"
    assert len(config.checks) == 13
    assert config.warnings() == []


def test_repo_config_copies_match_package_resources() -> None:
    project_root = Path(__file__).resolve().parent.parent
    for name in ("demo", "example"):
        packaged = (
            resources.files("mavlink_report")
            .joinpath(f"resources/{name}.yaml")
            .read_text(encoding="utf-8")
        )
        repo_copy = (project_root / "configs" / f"{name}.yaml").read_text(
            encoding="utf-8"
        )
        assert packaged == repo_copy


def test_source_flags_and_can_warnings() -> None:
    config = parse_config(
        {
            "report": {"title": "Sources"},
            "mavlink": {"connection": "path/to/file.tlog"},
            "can": {
                "channel": "can0",
                "log": "candump.log",
            },
            "checks": {"heartbeat_hz": {"min": 0.5}},
        }
    )
    assert config.mavlink_enabled()
    assert config.can_enabled()
    assert config.can_log_enabled()
    assert not config.can_live_enabled()
    assert config.active_sections() == ["mavlink", "can"]
    assert any("忽略" in warning for warning in config.warnings())

    can_only = parse_config(
        {
            "report": {"title": "CAN only"},
            "can": {"channel": "can0"},
            "checks": {"can_frame_rate_hz": {"min": 1}},
        }
    )
    assert can_only.active_sections() == ["can"]


def test_no_checks_warning() -> None:
    raw = _minimal()
    raw.pop("checks")
    config = parse_config(raw)
    assert any("checks" in warning for warning in config.warnings())


@pytest.mark.parametrize(
    "rule",
    [
        {"min": 3.4, "max": 3.2},
        {"min": 3.2, "warn_min": 3.1},
        {"max": 3.4, "warn_max": 3.5},
        {"warn_min": 3.5, "warn_max": 3.4},
        {},
        {"label": "no bounds"},
        {"max": "not a number"},
    ],
)
def test_invalid_check_rules(rule: dict) -> None:
    raw = _minimal()
    raw["checks"] = {"heartbeat_hz": rule}
    with pytest.raises(ConfigError):
        parse_config(raw)


def test_unknown_metric_and_unknown_field() -> None:
    raw = _minimal()
    raw["checks"]["no_such_metric"] = {"max": 1}
    with pytest.raises(ConfigError, match="未知指标"):
        parse_config(raw)

    raw = _minimal()
    raw["channels"] = []
    with pytest.raises(ConfigError, match="未知字段"):
        parse_config(raw)

    raw = _minimal()
    raw["capture"] = {"duration_s": 10, "unexpected": 1}
    with pytest.raises(ConfigError, match="未知字段"):
        parse_config(raw)


def test_invalid_values() -> None:
    raw = _minimal()
    raw["schema_version"] = 99
    with pytest.raises(ConfigError):
        parse_config(raw)

    raw = _minimal()
    raw["capture"] = {"duration_s": 0}
    with pytest.raises(ConfigError, match="duration_s"):
        parse_config(raw)

    raw = _minimal()
    raw["capture"] = {"sample_interval_s": -1}
    with pytest.raises(ConfigError, match="sample_interval_s"):
        parse_config(raw)

    raw = _minimal()
    raw["can"] = {"channel": "can0", "bitrate": 0}
    with pytest.raises(ConfigError, match="bitrate"):
        parse_config(raw)

    raw = _minimal()
    raw["mavlink"] = {"connection": "serial:/dev/ttyUSB0:57600", "dialect": ""}
    with pytest.raises(ConfigError, match="dialect"):
        parse_config(raw)


def test_invalid_yaml_file(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("report: [", encoding="utf-8")
    with pytest.raises(ConfigError, match="YAML"):
        load_config(bad)
    with pytest.raises(ConfigError, match="无法读取"):
        load_config(tmp_path / "missing.yaml")

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mavlink_report.errors import DataError
from mavlink_report.storage import (
    BundleMeta,
    SourceMeta,
    copy_bundle,
    load_bundle_meta,
    save_bundle_meta,
)


def _meta() -> BundleMeta:
    return BundleMeta(
        captured_at="2026-01-01T00:00:00+08:00",
        mavlink=SourceMeta(
            label="serial:/dev/ttyUSB0:57600",
            kind="live",
            file="mavlink.tlog",
            dialect="common",
        ),
        can=SourceMeta(
            label="socketcan:can0",
            kind="live",
            file="can.log",
            bitrate_bps=1_000_000,
        ),
        warnings=["a warning"],
    )


def test_metadata_roundtrip(tmp_path: Path) -> None:
    save_bundle_meta(_meta(), tmp_path)
    payload = json.loads((tmp_path / "capture.json").read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["mavlink"]["file"] == "mavlink.tlog"
    loaded = load_bundle_meta(tmp_path)
    assert loaded.captured_at == "2026-01-01T00:00:00+08:00"
    assert loaded.mavlink is not None
    assert loaded.mavlink.dialect == "common"
    assert loaded.can is not None
    assert loaded.can.bitrate_bps == 1_000_000
    assert loaded.warnings == ["a warning"]


def test_load_errors(tmp_path: Path) -> None:
    with pytest.raises(DataError, match="找不到"):
        load_bundle_meta(tmp_path)

    save_bundle_meta(_meta(), tmp_path)
    path = tmp_path / "capture.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["schema_version"] = 2
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(DataError, match="schema_version"):
        load_bundle_meta(tmp_path)

    save_bundle_meta(BundleMeta(captured_at="2026-01-01T00:00:00+08:00"), tmp_path)
    with pytest.raises(DataError, match="没有 MAVLink 或 CAN"):
        load_bundle_meta(tmp_path)


def test_path_traversal_and_absolute_paths_rejected(tmp_path: Path) -> None:
    save_bundle_meta(_meta(), tmp_path)
    path = tmp_path / "capture.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["mavlink"]["file"] = "../evil.tlog"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(DataError, match="越出采集目录"):
        load_bundle_meta(tmp_path)

    payload["mavlink"]["file"] = str(tmp_path / "evil.tlog")
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(DataError, match="相对路径"):
        load_bundle_meta(tmp_path)


def test_copy_bundle(tmp_path: Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    save_bundle_meta(_meta(), source)
    (source / "mavlink.tlog").write_bytes(b"fake tlog")
    (source / "can.log").write_text("fake can\n", encoding="utf-8")
    copy_bundle(source, target)
    assert (target / "capture.json").is_file()
    assert (target / "mavlink.tlog").read_bytes() == b"fake tlog"
    assert (target / "can.log").is_file()
    copy_bundle(source, source)


def test_copy_bundle_missing_raw_file(tmp_path: Path) -> None:
    source = tmp_path / "source"
    save_bundle_meta(_meta(), source)
    with pytest.raises(DataError):
        copy_bundle(source, tmp_path / "target")

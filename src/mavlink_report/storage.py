"""Read and write capture bundle metadata."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .errors import DataError

CAPTURE_FILENAME = "capture.json"
SCHEMA_VERSION = 1


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass(slots=True)
class SourceMeta:
    label: str
    kind: str
    file: str
    dialect: str | None = None
    bitrate_bps: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "kind": self.kind,
            "file": self.file,
            "dialect": self.dialect,
            "bitrate_bps": self.bitrate_bps,
        }

    @classmethod
    def from_dict(cls, data: Any, where: str) -> "SourceMeta":
        if not isinstance(data, dict):
            raise DataError(f"{where} 格式无效")
        try:
            label = str(data["label"])
            kind = str(data["kind"])
            file = str(data["file"])
        except (KeyError, TypeError) as exc:
            raise DataError(f"{where} 缺少字段: {exc}") from exc
        dialect = data.get("dialect")
        bitrate = data.get("bitrate_bps")
        return cls(
            label=label,
            kind=kind,
            file=file,
            dialect=str(dialect) if dialect is not None else None,
            bitrate_bps=int(bitrate) if bitrate is not None else None,
        )


@dataclass(slots=True)
class BundleMeta:
    captured_at: str
    mavlink: SourceMeta | None = None
    can: SourceMeta | None = None
    warnings: list[str] = field(default_factory=list)
    schema_version: int = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "captured_at": self.captured_at,
            "mavlink": self.mavlink.to_dict() if self.mavlink else None,
            "can": self.can.to_dict() if self.can else None,
            "warnings": list(self.warnings),
        }


def safe_relative(base: Path, relative: str, *, what: str) -> Path:
    path = Path(relative)
    if path.is_absolute():
        raise DataError(f"{what} 路径必须是相对路径: {relative!r}")
    candidate = (base / path).resolve()
    try:
        candidate.relative_to(base.resolve())
    except ValueError as exc:
        raise DataError(f"{what} 路径越出采集目录: {relative!r}") from exc
    return candidate


def save_bundle_meta(meta: BundleMeta, directory: str | Path) -> Path:
    base = Path(directory)
    base.mkdir(parents=True, exist_ok=True)
    path = base / CAPTURE_FILENAME
    path.write_text(
        json.dumps(meta.to_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def load_bundle_meta(directory: str | Path) -> BundleMeta:
    base = Path(directory).expanduser().resolve()
    path = base / CAPTURE_FILENAME
    if not path.is_file():
        raise DataError(f"找不到采集元数据: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DataError(f"无法读取采集元数据 {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise DataError(f"采集元数据格式无效: {path}")
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise DataError(
            f"不支持的 capture schema_version: {payload.get('schema_version')!r}"
        )
    captured_at = payload.get("captured_at")
    if not isinstance(captured_at, str):
        raise DataError("capture.json 缺少 captured_at")
    warnings = [str(item) for item in payload.get("warnings", [])]
    mavlink = (
        SourceMeta.from_dict(payload["mavlink"], "capture.json.mavlink")
        if payload.get("mavlink") is not None
        else None
    )
    can = (
        SourceMeta.from_dict(payload["can"], "capture.json.can")
        if payload.get("can") is not None
        else None
    )
    if mavlink is None and can is None:
        raise DataError("capture.json 中没有 MAVLink 或 CAN 数据源")
    if mavlink is not None:
        safe_relative(base, mavlink.file, what="mavlink")
    if can is not None:
        safe_relative(base, can.file, what="can")
    return BundleMeta(
        captured_at=captured_at,
        mavlink=mavlink,
        can=can,
        warnings=warnings,
        schema_version=SCHEMA_VERSION,
    )


def copy_bundle(input_dir: str | Path, output_dir: str | Path) -> None:
    source_base = Path(input_dir).expanduser().resolve()
    target_base = Path(output_dir).expanduser().resolve()
    if source_base == target_base:
        return
    meta = load_bundle_meta(source_base)
    target_base.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_base / CAPTURE_FILENAME, target_base / CAPTURE_FILENAME)
    for source in (meta.mavlink, meta.can):
        if source is None:
            continue
        input_path = safe_relative(source_base, source.file, what="capture")
        if not input_path.is_file():
            raise DataError(f"找不到原始数据文件: {input_path}")
        output_path = safe_relative(target_base, source.file, what="capture")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(input_path, output_path)

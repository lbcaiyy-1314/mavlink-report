"""CAN recording, candump log parsing and DroneCAN node health decoding."""

from __future__ import annotations

import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import can
import dronecan
from can.io.canutils import CanutilsLogReader, CanutilsLogWriter
from dronecan import transport

from .errors import CaptureError
from .models import (
    CanIdStat,
    CanSummary,
    DroneCanNode,
    DroneCanSummary,
)

NODE_STATUS_DTID = dronecan.get_dronecan_data_type(
    dronecan.uavcan.protocol.NodeStatus()
).default_dtid
HEALTH_NAMES = {
    0: "OK",
    1: "WARNING",
    2: "ERROR",
    3: "CRITICAL",
}
MODE_NAMES = {
    0: "OPERATIONAL",
    1: "INITIALIZATION",
    2: "MAINTENANCE",
    3: "SOFTWARE_UPDATE",
    7: "OFFLINE",
}
ONLINE_TIMEOUT_S = 3.0


def _estimate_frame_bits(message: can.Message) -> int:
    """Rough classic/FD frame bit count without bit stuffing or FD data phase."""
    if message.is_error_frame:
        return 0
    if message.is_remote_frame:
        data_bits = 0
    else:
        data_bits = 8 * len(message.data)
    if message.is_extended_id:
        overhead = 67
    else:
        overhead = 47
    if message.is_fd:
        overhead += 12
    return overhead + data_bits


class _CanAccumulator:
    def __init__(
        self,
        *,
        bitrate_bps: int | None,
        sample_interval_s: float,
    ) -> None:
        self.bitrate_bps = bitrate_bps
        self.sample_interval_s = max(0.01, sample_interval_s)
        self.start_time: float | None = None
        self.end_time: float | None = None
        self.frame_count = 0
        self.error_frames = 0
        self.total_bits = 0
        self.id_counts: dict[tuple[int, bool], int] = defaultdict(int)
        self.id_dlc: dict[tuple[int, bool], int] = {}
        self.id_sample: dict[tuple[int, bool], str] = {}
        self.buckets: dict[int, dict[str, int]] = defaultdict(
            lambda: {"frames": 0, "errors": 0, "bits": 0}
        )
        self.transfer_manager = transport.TransferManager()
        self.nodes: dict[int, dict[str, Any]] = {}
        self.decode_errors = 0
        self.warnings: list[str] = []
        self.known_types = set(dronecan.DATATYPES)
        self.kind_message = dronecan.dsdl.CompoundType.KIND_MESSAGE
        self.kind_service = dronecan.dsdl.CompoundType.KIND_SERVICE

    def _dronecan_dtid(self, identifier: int) -> tuple[int, bool] | None:
        service = bool(identifier & 0x80)
        source = identifier & 0x7F
        if service:
            dtid = (identifier >> 16) & 0xFF
            kind = self.kind_service
        else:
            dtid = (identifier >> 8) & (0xFFFF if source else 0x3)
            kind = self.kind_message
        if (dtid, kind) not in self.known_types:
            return None
        return dtid, service

    def _process_dronecan(self, frame: can.Message) -> None:
        if not frame.is_extended_id or frame.is_error_frame or frame.is_remote_frame:
            return
        if self._dronecan_dtid(frame.arbitration_id) is None:
            return
        transport_frame = transport.Frame(
            frame.arbitration_id,
            bytes(frame.data),
            ts_monotonic=frame.timestamp,
            ts_real=frame.timestamp,
            canfd=frame.is_fd,
        )
        completed = self.transfer_manager.receive_frame(transport_frame)
        if not completed:
            return
        transfer = transport.Transfer()
        try:
            transfer.from_frames(completed)
        except transport.TransferError:
            self.decode_errors += 1
            return
        if transfer.data_type_id != NODE_STATUS_DTID or transfer.service_not_message:
            return
        try:
            payload = transfer.payload
            node_id = int(transfer.source_node_id)
            self.nodes[node_id] = {
                "last_seen": float(frame.timestamp),
                "uptime_s": int(payload.uptime_sec),
                "health": int(payload.health),
                "mode": int(payload.mode),
                "vendor_status_code": int(payload.vendor_specific_status_code),
            }
        except (AttributeError, TypeError, ValueError):
            self.decode_errors += 1

    def process(self, message: can.Message) -> None:
        timestamp = float(message.timestamp) if message.timestamp else time.time()
        if self.start_time is None:
            self.start_time = timestamp
        self.end_time = timestamp
        self.frame_count += 1
        if message.is_error_frame:
            self.error_frames += 1
        bits = _estimate_frame_bits(message)
        self.total_bits += bits
        key = (int(message.arbitration_id), bool(message.is_extended_id))
        self.id_counts[key] += 1
        self.id_dlc[key] = max(self.id_dlc.get(key, 0), int(message.dlc))
        if key not in self.id_sample:
            self.id_sample[key] = bytes(message.data).hex().upper()
        index = int((timestamp - (self.start_time or timestamp)) / self.sample_interval_s)
        bucket = self.buckets[index]
        bucket["frames"] += 1
        bucket["errors"] += int(message.is_error_frame)
        bucket["bits"] += bits
        self._process_dronecan(message)

    def finish(self, source: str) -> CanSummary:
        if self.start_time is None or self.frame_count == 0:
            raise CaptureError(
                "未收到任何 CAN 帧。请检查 CAN 接口、通道、波特率和终端电阻。"
            )
        end_time = self.end_time or self.start_time
        duration = max(0.0, end_time - self.start_time)
        frame_rate = self.frame_count / duration if duration > 0 else None
        bus_load = None
        if self.bitrate_bps and duration > 0:
            bus_load = self.total_bits / (duration * self.bitrate_bps) * 100.0
        top_ids = [
            CanIdStat(
                identifier=identifier,
                extended=extended,
                count=count,
                rate_hz=count / duration if duration > 0 else 0.0,
                dlc=self.id_dlc[key],
                sample_data=self.id_sample.get(key, ""),
            )
            for key, count in sorted(
                self.id_counts.items(), key=lambda item: (-item[1], item[0])
            )
            for identifier, extended in [key]
        ]
        timeline: list[dict[str, float | int | None]] = []
        max_bin = max(self.buckets) if self.buckets else 0
        for index in range(max_bin + 1):
            bucket = self.buckets.get(index, {"frames": 0, "errors": 0, "bits": 0})
            timeline.append(
                {
                    "t": index * self.sample_interval_s,
                    "frames": int(bucket["frames"]),
                    "frame_rate_hz": (
                        bucket["frames"] / self.sample_interval_s if duration > 0 else None
                    ),
                    "error_frames": int(bucket["errors"]),
                    "bus_load_pct": (
                        bucket["bits"]
                        / (self.sample_interval_s * self.bitrate_bps)
                        * 100.0
                        if self.bitrate_bps
                        else None
                    ),
                }
            )
        nodes: list[DroneCanNode] = []
        for node_id, value in sorted(self.nodes.items()):
            last_seen = float(value["last_seen"])
            health = int(value["health"])
            mode = int(value["mode"])
            online = end_time - last_seen <= ONLINE_TIMEOUT_S
            nodes.append(
                DroneCanNode(
                    node_id=node_id,
                    health=health,
                    health_name=HEALTH_NAMES.get(health, str(health)),
                    mode=mode,
                    mode_name=MODE_NAMES.get(mode, str(mode)),
                    uptime_s=int(value["uptime_s"]),
                    last_seen_s=max(0.0, last_seen - self.start_time),
                    online=online,
                    vendor_status_code=int(value.get("vendor_status_code", 0)),
                )
            )
        online_nodes = sum(1 for node in nodes if node.online)
        unhealthy_nodes = sum(1 for node in nodes if node.health != 0)
        dronecan_summary = DroneCanSummary(
            nodes=nodes,
            nodes_seen=len(nodes),
            nodes_online=online_nodes,
            unhealthy_nodes=unhealthy_nodes,
            decode_errors=self.decode_errors,
        )
        return CanSummary(
            source=source,
            bitrate_bps=self.bitrate_bps,
            duration_s=duration,
            frame_count=self.frame_count,
            frame_rate_hz=frame_rate,
            unique_ids=len(self.id_counts),
            error_frame_count=self.error_frames,
            bus_load_pct=bus_load,
            top_ids=top_ids,
            timeline=timeline,
            dronecan=dronecan_summary,
            warnings=self.warnings,
        )


def analyze_can_file(
    path: str | Path,
    *,
    bitrate_bps: int | None,
    source: str | None = None,
    sample_interval_s: float = 1.0,
) -> CanSummary:
    """Analyse a candump-style CAN log containing classic and/or FD frames."""
    log_path = Path(path).expanduser()
    if not log_path.is_file():
        raise CaptureError(f"找不到 CAN 日志文件: {log_path}")
    accumulator = _CanAccumulator(
        bitrate_bps=bitrate_bps,
        sample_interval_s=sample_interval_s,
    )
    try:
        with CanutilsLogReader(str(log_path)) as reader:
            for message in reader:
                accumulator.process(message)
    except Exception as exc:
        raise CaptureError(f"解析 CAN 日志失败 {log_path}: {exc}") from exc
    return accumulator.finish(source or str(log_path))


def record_can_live(
    interface: str,
    channel: str,
    bitrate: int,
    duration_s: float,
    out_path: str | Path,
) -> int:
    """Record a live python-can bus to a candump-compatible log."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + max(0.1, duration_s)
    count = 0
    try:
        bus = can.Bus(interface=interface, channel=channel, bitrate=bitrate)
    except Exception as exc:
        raise CaptureError(
            f"无法打开 CAN 接口 {interface}:{channel}: {exc}"
        ) from exc
    try:
        with CanutilsLogWriter(str(out), channel=channel) as writer:
            while time.monotonic() < deadline:
                remaining = deadline - time.monotonic()
                message = bus.recv(timeout=min(0.25, max(0.01, remaining)))
                if message is None:
                    continue
                writer.on_message_received(message)
                count += 1
    except Exception as exc:
        raise CaptureError(f"采集 CAN 接口 {interface}:{channel} 失败: {exc}") from exc
    finally:
        try:
            bus.shutdown()
        except Exception:
            pass
    if count == 0:
        raise CaptureError(
            f"{duration_s:g} 秒内没有收到 CAN 帧（{interface}:{channel}）"
        )
    return count

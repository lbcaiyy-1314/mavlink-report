# Changelog

## 0.1.0 — 2026-12-24

Initial public release.

- MAVLink `.tlog` replay and live `serial:` / `udp:` / `tcp:` capture via pymavlink.
- CAN candump log replay and live `python-can` capture, with optional DroneCAN `NodeStatus` decoding.
- YAML threshold checks with PASS / WARN / FAIL / SKIP and hard / advisory bounds.
- Self-contained HTML report with inline SVG charts, plus Markdown and JSON outputs.
- Capture bundle with preserved raw logs and `capture.json`, plus `analyze` re-evaluation.
- Built-in deterministic demo data with deliberate MAVLink sequence gaps and a DroneCAN unhealthy node.
- CLI quality gate (`--fail-on fail|warn`), config validation, `doctor` and `init-config`.
- Test suite covering config validation, tlog/candump parsing, DroneCAN decoding, live UDP/virtual CAN capture, report rendering and CLI workflows.

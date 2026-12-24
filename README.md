# mavlink-report

[![CI](https://github.com/lbcaiyy-1314/mavlink-report/actions/workflows/ci.yml/badge.svg)](https://github.com/lbcaiyy-1314/mavlink-report/actions/workflows/ci.yml)
[![Python 3.10 | 3.12](https://img.shields.io/badge/python-3.10%20%7C%203.12-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)

**轻量级 MAVLink / CAN / DroneCAN 通信解析与链路巡检工具。**
把串口/UDP/TCP 遥测、`.tlog` 和 candump 日志转成工程师能直接看的自包含 HTML 报告：指标、趋势图、PASS/WARN/FAIL/SKIP 判定、原始证据一应俱全。

> 只读分析：工具不会向飞控发送任何指令。

![Demo report preview](assets/report-preview.png)

## Demo / 在线示例

- 在线报告：<https://lbcaiyy-1314.github.io/mavlink-report/>
- 仓库内示例：`examples/demo-report/`（HTML、Markdown、JSON、原始日志）
- 一条命令重新生成：

```bash
mavlink-report demo
# 打开 reports/demo/report.html
```

内置模拟数据故意制造了 **2 个 MAVLink 序号缺口** 和 **1 个 DroneCAN 异常节点**。演示配置会得到 `1 FAIL + 1 WARN + 13 PASS` 的结论，用来展示 WARN/FAIL 如何触发以及如何追溯到原始证据。

---

## English quickstart

`mavlink-report` captures MAVLink telemetry (serial / UDP / TCP / `.tlog`) and raw CAN or DroneCAN traffic (live python-can interface or candump-compatible `.log`), evaluates YAML thresholds, and writes a self-contained HTML report plus Markdown and JSON.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

mavlink-report demo
# open reports/demo/report.html

# Replay existing logs
mavlink-report capture --config configs/example.yaml \
  --mavlink /path/to/flight.tlog \
  --can-log /path/to/can.log \
  --out reports/flight

# Live MAVLink serial + live SocketCAN
mavlink-report capture --config configs/example.yaml \
  --mavlink serial:/dev/ttyUSB0:57600 \
  --can-interface socketcan --can-channel can0 --can-bitrate 1000000 \
  --duration 30 --out reports/bench
```

The HTML report has no CDN, no JavaScript and no external assets. Raw logs stay in the output folder for evidence. Use `--fail-on fail` or `--fail-on warn` to turn the same checks into a CI quality gate (exit code `2`).

---

## 设计目标

MAVLink / CAN 链路的观测信息往往分散在多个界面：链路丢包、电池电压、GPS 状态、CPU 负载、电台 RSSI、DroneCAN 节点健康等。单次“看起来正常”的判断不容易复现，也不方便作为回归测试或交付记录。

`mavlink-report` 把这条链路压缩成 **一条命令 + 一个自包含报告**：

```text
raw logs (tlog / candump) or live transport
        ↓
metrics (link, battery, GPS, RC/radio, DroneCAN nodes, CAN bus)
        ↓
YAML checks → PASS / WARN / FAIL / SKIP
        ↓
self-contained HTML + Markdown + JSON + raw evidence
```

它不是 QGroundControl、MAVProxy 或完整飞控日志分析器的替代品。它关注的是**可重复的链路验收、测试记录和 CI 质量门禁**。

## 功能

- **MAVLink**
  - 离线解析标准 `.tlog`（timestamps + raw frames）
  - 实时采集：`serial:/dev/ttyUSB0:57600`、`udpin:0.0.0.0:14550`、`tcp:host:port` 等 pymavlink 连接串
  - 指标：消息总数/频率、心跳频率与抖动、序号缺口与丢失率估计、系统/组件数、电池电压/电流/剩余电量、CPU 负载、传感器健康、GPS fix/卫星/HDOP、RC RSSI、电台 RSSI/接收错误、STATUSTEXT 警告/错误
  - 自动识别主 system/component（心跳最多者）并展示载具类型、自动驾驶仪和系统状态
- **CAN / DroneCAN**
  - 离线解析 `candump -L` 兼容 `.log`（classic CAN 与 FD 帧）
  - 实时采集：`python-can` 支持的接口（如 `socketcan`、`slcan`、`virtual`）
  - 指标：帧数、帧率、唯一 ID、错误帧、估算总线负载、Top CAN ID
  - 解码 DroneCAN `NodeStatus`（DTID 341），给出节点健康、模式、运行时间、最后出现时间和在线状态
  - 自动忽略非 DroneCAN 的扩展帧，不把普通 CAN 流量误算成 DroneCAN 解码错误
- **检查与报告**
  - YAML 阈值：硬性 `min`/`max` → FAIL，建议性 `warn_min`/`warn_max` → WARN
  - 缺指标 → SKIP；采集包没有某个数据源时，对应数据源的检查不参与报告
  - 自包含 HTML：深色 hero、总体结论、关键发现、指标卡片、纯 SVG 时序图、检查表、原始证据链接
  - 同时输出 Markdown 和机器可读 JSON
  - 保留原始 `mavlink.tlog`、`can.log`、`capture.json`
  - `analyze` 可以在**不重新采集**的情况下用新阈值/新报告元数据重新生成报告
- **工程化**
  - `--fail-on fail|warn` 质量门禁，退出码 2
  - `validate-config`、`init-config`、`doctor`
  - 49 项 pytest：配置校验、tlog/candump 解析、DroneCAN 多帧解码、实时 UDP/virtual CAN 采集、报告转义和 CLI 工作流
  - GitHub Actions：Python 3.10 / 3.12 测试、ruff、demo 构建、wheel/sdist、GitHub Pages 演示

## 支持的数据源

| 数据源 | 实时 | 离线 | 说明 |
| --- | --- | --- | --- |
| MAVLink 串口 | `serial:/dev/ttyUSB0:57600` | — | pymavlink 标准连接串 |
| MAVLink UDP | `udpin:0.0.0.0:14550` | — | 监听地面站/飞控转发的 UDP |
| MAVLink TCP | `tcp:127.0.0.1:5760` | — | 标准 TCP 连接 |
| MAVLink `.tlog` | — | `--mavlink flight.tlog` | 带时间戳的 MAVLink 帧 |
| CAN 实时 | `--can-interface socketcan --can-channel can0` | — | 由 python-can 驱动 |
| CAN 日志 | — | `--can-log can.log` | `candump -L` 兼容格式 |
| DroneCAN | 包含在 CAN 采集中 | 包含在 CAN 日志中 | 仅解码 `NodeStatus` |

> **关于“MAVLink 走 CAN”**：MAVLink 的常规链路是串口/UDP/TCP；无人机上的 CAN 通常承载 DroneCAN/UAVCAN。当前版本直接解析原始 CAN 帧并解码 DroneCAN `NodeStatus`，**不解析封装在 CAN 帧里的 MAVLink 报文**（如 `CAN_FRAME` 转发）。如果你的项目是这种拓扑，需要额外加一层 CAN → MAVLink 拆包逻辑。

## 安装

要求 Python ≥ 3.10。当前未发布到 PyPI，请从源码安装：

```bash
git clone https://github.com/lbcaiyy-1314/mavlink-report.git
cd mavlink-report
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"     # 开发 + 测试
# 或只安装运行时：
pip install .
```

Linux 上实时 socketcan 通常需要先配置接口（例如 `sudo ip link set can0 up type can bitrate 1000000`）；串口设备需要当前用户有读写权限。`mavlink-report doctor` 会列出当前发现的串口和 CAN 网络接口。

## 快速开始（中文）

### 1. 生成演示报告

```bash
mavlink-report demo
```

默认输出到 `reports/demo/`。直接打开 `reports/demo/report.html`。

### 2. 初始化自己的配置

```bash
mavlink-report init-config
code mavlink-report.yaml
mavlink-report validate-config mavlink-report.yaml
```

### 3. 实时采集

```bash
# 串口 MAVLink + SocketCAN，同时采集 30 秒
mavlink-report capture --config mavlink-report.yaml \
  --mavlink serial:/dev/ttyUSB0:57600 \
  --can-interface socketcan --can-channel can0 --can-bitrate 1000000 \
  --duration 30 --out reports/bench-01

# 只采集 MAVLink UDP
mavlink-report capture --config mavlink-report.yaml \
  --mavlink udpin:0.0.0.0:14550 --duration 20 --out reports/udp-01
```

### 4. 回放已有日志

```bash
mavlink-report capture --config mavlink-report.yaml \
  --mavlink flight.tlog \
  --can-log can.log \
  --out reports/replay-01
```

`--mavlink` 和 `--can-log` 会覆盖配置里的对应数据源；只给其中一个就只分析该数据源。离线文件回放会复制原始文件到输出目录，`capture.json` 记录来源类型和文件名。

### 5. 修改阈值后重新分析

```bash
mavlink-report analyze --config tighter-rules.yaml \
  --input reports/bench-01 --out reports/bench-01-retest
```

`analyze` 会重新解析采集包里的原始日志，因此不需要重新连接飞控/总线，也能保持同一份采集证据。

### 6. 质量门禁

```bash
mavlink-report capture --config mavlink-report.yaml \
  --mavlink flight.tlog --can-log can.log \
  --out reports/regression --fail-on warn
```

- 退出码 `0`：通过门禁（或无超限项）
- 退出码 `2`：存在 FAIL（`--fail-on fail`）或 WARN/FAIL（`--fail-on warn`）
- 退出码 `1`：配置/采集/解析错误

可以直接放进 CI 或测试脚本：

```yaml
- name: Validate telemetry bundle
  run: mavlink-report analyze --config configs/ci.yaml --input fixtures/bench --fail-on warn
```

## 配置

完整示例见 [`configs/example.yaml`](configs/example.yaml) 和 [`configs/demo.yaml`](configs/demo.yaml)。

```yaml
schema_version: 1

report:
  title: "MAVLink / CAN 链路巡检"
  device: "Lab Drone"
  operator: "Test Operator"
  notes: "上电或回归测试时采集"

capture:
  duration_s: 10.0          # 实时采集时长；文件回放时忽略
  sample_interval_s: 1.0    # HTML 趋势图的时间切片

mavlink:
  connection: "serial:/dev/ttyUSB0:57600"
  dialect: "common"

can:
  interface: "socketcan"
  channel: ""               # 留空则不实时采集 CAN
  bitrate: 1000000
  log: ""                   # 设置后优先于实时 CAN

checks:
  heartbeat_hz:
    min: 0.5
    max: 2.0
    label: "心跳频率"
  seq_loss_pct:
    max: 5.0
    warn_max: 0.5
  battery_voltage_min_v:
    min: 10.5
  dronecan_unhealthy_nodes:
    max: 0
```

### checks 语义

- `min` / `max`：硬边界，超出即 **FAIL**
- `warn_min` / `warn_max`：建议边界，超出即 **WARN**
- 必须在 `min`/`max`/`warn_min`/`warn_max` 中至少提供一个
- 未知指标、非法边界（如 `min > max`、`warn_min < min`、`warn_max > max`）会在加载配置时直接报错
- 指标不存在（例如飞控没有发送 `SYS_STATUS`）→ **SKIP**
- 采集包不含某个数据源时，该数据源的检查不参与报告
- 总体结论优先级：`FAIL > WARN > PASS > SKIP > 未检查`

### MAVLink 指标

| 指标 | 含义 |
| --- | --- |
| `message_count` / `message_rate_hz` | 消息总数 / 消息频率 |
| `system_count` / `component_count` | 出现的 system / component 数量 |
| `heartbeat_hz` / `heartbeat_jitter_ms` | 主心跳频率 / 心跳间隔标准差 |
| `seq_gap_count` / `seq_loss_pct` | 每个 system/component 的 8-bit 序号缺口 / 估计丢失率 |
| `battery_voltage_min_v` / `battery_voltage_last_v` | 最低 / 末尾电池电压 |
| `battery_current_max_a` / `battery_remaining_min_pct` | 最大电流 / 最低剩余电量 |
| `cpu_load_max_pct` | 飞控 CPU 负载峰值 |
| `sensor_unhealthy_count` | `SYS_STATUS` 中存在但标记为不健康的传感器数量峰值 |
| `gps_fix_type_min` / `gps_satellites_min` / `gps_hdop_max` | 最低 fix 类型 / 最少卫星数 / 最大 HDOP |
| `rc_rssi_min` | RC RSSI 最小值 |
| `radio_rssi_min` / `radio_remote_rssi_min` / `radio_rxerrors` | 本地/远端电台 RSSI 与累计接收错误 |
| `statustext_error_count` / `statustext_warning_count` | 错误级 / 警告级 `STATUSTEXT` 数量 |

### CAN / DroneCAN 指标

| 指标 | 含义 |
| --- | --- |
| `can_frame_count` / `can_frame_rate_hz` | 帧总数 / 帧率 |
| `can_unique_ids` | 唯一 CAN ID 数量 |
| `can_error_frames` | 错误帧数量 |
| `can_bus_load_pct` | 基于帧位数和标称波特率的估算负载 |
| `dronecan_nodes_seen` / `dronecan_nodes_online` | 出现的 DroneCAN 节点 / 最后一次出现距采集结束 ≤3 秒的节点 |
| `dronecan_unhealthy_nodes` | 最新 `NodeStatus.health != OK` 的节点数 |
| `dronecan_decode_errors` | 已知 DroneCAN 类型传输的解码错误数 |

### 估算口径

- **MAVLink 丢失率**：按 `(system, component)` 跟踪 8-bit 序号，`丢失率 = 缺口数 / (已收消息数 + 缺口数)`。它无法发现从未到达的首帧，也不能区分乱序/重复帧，只适合作为链路健康趋势指标。
- **心跳抖动**：主心跳（心跳最多且稳定）的相邻间隔总体标准差。只有 ≥3 次心跳才计算。
- **CAN 总线负载**：按经典 CAN 帧位数估算（标准帧 47 + 8×DLC，扩展帧 67 + 8×DLC；FD 帧额外加 12 bit），不含位填充，FD 统一按标称波特率计算。用于趋势和粗略告警，不用于精确总线预算。
- **DroneCAN 在线**：最后一次成功解码的 `NodeStatus` 距采集结束 ≤3 秒。`health` / `mode` 取最新值。
- **STATUSTEXT**：报告中只保留 severity ≤4（warning/error）的文本；`info` 级别不进入状态文本表。

## 报告与采集包

一次 `capture` 会得到：

```text
reports/bench-01/
├── report.html      # 自包含报告，可直接双击打开/发送
├── report.md        # 便于粘贴到 issue / 测试记录
├── report.json      # 机器可读结果
├── capture.json     # 采集元数据（来源、类型、原始文件名、波特率等）
├── mavlink.tlog     # 原始 MAVLink 证据（如有）
└── can.log          # 原始 candump 日志（如有）
```

HTML 里只使用内联 CSS 和纯 SVG 图表；没有 CDN、没有 JavaScript、没有外部字体。配置标题、操作员、备注和来源路径都会做 HTML 转义。

## 演示数据

`mavlink-report demo` 使用确定性（固定时间戳、固定随机模式）模拟数据：

- 81 条 MAVLink 消息，9.5 秒，1 Hz 心跳，电池从 12.4 V 降到 11.8 V
- 每个 system/component 的序号序列中插入 2 个缺口 → 估计丢失率 2.41% → 触发 `seq_loss_pct` 的 WARN
- 3 个 DroneCAN 节点，其中 node 12 的 `health = ERROR` → 触发 `dronecan_unhealthy_nodes` 的 FAIL
- 另外注入普通标准帧 `0x123` / `0x2AB`，用于验证非 DroneCAN 流量不会被误判为节点
- 演示配置共 15 项检查：13 PASS、1 WARN、1 FAIL

## 验证状态与限制

**已验证：**

- 49 项自动化测试：配置校验、`.tlog` 生成/解析、candump 解析、DroneCAN `NodeStatus` 多帧解码、检查逻辑、报告转义、CLI 工作流
- 实时采集路径：MAVLink UDP 回环、python-can `virtual` 总线（在本仓库测试中）
- 离线回放：pymavlink 与 python-can 标准库解析路径
- Python 3.12 本地；CI 覆盖 Python 3.10 和 3.12

**尚未在真实硬件上验证：**

- 真实飞控 + USB 串口适配器的波特率/丢包/长时间运行
- 真实 SocketCAN 接口与物理终端电阻、总线错误场景
- 不同 ArduPilot/PX4 固件版本的消息差异和 `dialect` 兼容性

这个项目目前是 **协议层/工具层验证完成、真机台架验证待做** 的开源工具。第一次用于真实设备时，建议先用 `duration_s: 10` 做一次短采集，并与 QGroundControl、MAVProxy 或总线分析工具交叉核对，再作为正式验收依据。

**明确的非目标：**

- 不是飞控地面站，不发送任何 MAVLink 指令
- 不解析 ArduPilot DataFlash `.bin`、PX4 ULog 等完整飞控日志（v0.1 只支持 `.tlog`）
- 不解析封装在 CAN 帧中的 MAVLink 消息
- 不做 EKF 方差/振动频谱等飞控内部估计器诊断
- 实时 CAN 采集按 python-can 接口默认方式打开；CAN FD 实时抓包需要接口/驱动显式开启 FD（离线 candump 日志中的 FD 帧可解析，负载按标称波特率估算）
- 不是安全关键认证工具

## 开发

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

ruff check src tests
pytest -q
mavlink-report demo --out reports/demo
```

测试组织：

| 文件 | 覆盖 |
| --- | --- |
| `tests/test_config.py` | YAML schema、指标白名单、边界校验、资源副本 |
| `tests/test_mavlink.py` | tlog 解析、序号缺口、心跳/电池/GPS/电台/状态文本 |
| `tests/test_can.py` | candump 解析、CAN 负载、DroneCAN 节点健康 |
| `tests/test_live.py` | MAVLink UDP 与 python-can virtual 实时录制 |
| `tests/test_analysis.py` | PASS/WARN/FAIL/SKIP、总体结论、缺失数据源过滤 |
| `tests/test_storage.py` | capture 元数据、路径安全、采集包复制 |
| `tests/test_report.py` | 自包含 HTML、Markdown、JSON、XSS 转义 |
| `tests/test_cli.py` | demo/capture/analyze/validate/init/doctor 与质量门禁 |

## Roadmap

- 可选解析 `.bin` / ULog（把 ArduPilot/PX4 飞行日志也纳入同一套检查）
- 更多 DroneCAN 数据类型（`BatteryInfo`、`ESC` 状态、`GNSS` 等）
- 更精确的 CAN FD 位时间与位填充估算
- 报告对比（两次采集 diff）与趋势归档
- 可插拔的额外检查（EKF 方差、振动、磁罗盘等）
- 发布到 PyPI 与 `pipx` 一键安装

## License

MIT © mavlink-report contributors. 见 [LICENSE](LICENSE)。

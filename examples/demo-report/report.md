# MAVLink / DroneCAN 链路巡检

**总体结论：** ❌ 失败 — 1 项失败，1 项警告（共 15 项检查）

- **设备**：Demo Drone
- **操作员**：mavlink-report demo
- **采集时间**：2026-12-24 00:14:05 +0800
- **报告生成**：2026-12-24 00:14:05 +0800
- **HTML 报告**：[report.html](report.html)

> 模拟数据：故意注入 2 个 MAVLink 序号缺口和 1 个 DroneCAN 异常节点，用于展示 WARN / FAIL 判定。

> **模拟数据：** 本报告使用内置模拟 MAVLink 遥测和 DroneCAN/CAN 数据生成，不代表真实设备状态。

## 关键发现

- ⚠️ **MAVLink · 估计消息丢失率** — 实测 2.41 %，高于建议上限 0.50 %（判据：≤ 5.00 %（建议 ≤ 0.50 %））
- ❌ **CAN · DroneCAN 异常节点** — 实测 1 个，高于上限 0 个（判据：≤ 0 个）

## 采集信息

- **来源**：内置模拟 MAVLink 遥测；内置模拟 CAN / DroneCAN
- **工具**：mavlink-report 0.1.0

## 数据源分析

### MAVLink 遥测 — ⚠️ 警告

来源：内置模拟 MAVLink 遥测（模拟演示）

- 主系统：1 / 1
- 载具类型：Quadrotor
- 自动驾驶仪：ArduPilot Mega
- 系统状态：Active
- 消息：81 条 / 9.50 s / 8.53 Hz

**状态文本：**
- `6.00s` WARNING: PreArm: EKF compass variance

| 状态 | 检查项 | 实测 | 判据 |
| --- | --- | --- | --- |
| ✅ 通过 | 心跳频率 (`heartbeat_hz`) | 1.053 Hz | 0.500 – 2.000 Hz |
| ✅ 通过 | 消息频率 (`message_rate_hz`) | 8.53 Hz | ≥ 5.00 Hz |
| ⚠️ 警告 | 估计消息丢失率 (`seq_loss_pct`) | 2.41 % | ≤ 5.00 %（建议 ≤ 0.50 %） |
| ✅ 通过 | 最低电池电压 (`battery_voltage_min_v`) | 11.80 V | ≥ 11.20 V |
| ✅ 通过 | 最低剩余电量 (`battery_remaining_min_pct`) | 81.0 % | ≥ 20.0 % |
| ✅ 通过 | 最大 CPU 负载 (`cpu_load_max_pct`) | 57.5 % | ≤ 85.0 % |
| ✅ 通过 | 最低 GPS Fix 类型 (`gps_fix_type_min`) | 3 | ≥ 3 |
| ✅ 通过 | 最少卫星数 (`gps_satellites_min`) | 12 颗 | ≥ 8 颗 |
| ✅ 通过 | 错误级状态文本 (`statustext_error_count`) | 0 条 | ≤ 0 条 |

**其他测量：**
- 消息总数: 81 条
- 系统数: 1 个
- 组件数: 1 个
- 心跳抖动 (σ): 0.00 ms
- 序号缺口: 2 个
- 末尾电池电压: 11.80 V
- 最大电池电流: 20.49 A
- 不健康传感器数（最大）: 0 个
- 最大 HDOP: 0.98
- 最低 RC RSSI: 238
- 最低电台 RSSI: 188
- 最低远端 RSSI: 176
- 电台接收错误: 0 次
- 警告级状态文本: 1 条

[原始数据](mavlink.tlog)

### CAN 总线 — ❌ 失败

来源：内置模拟 CAN / DroneCAN（模拟演示）

- 帧数：130，唯一 ID：5
- 波特率：1 Mbit/s
- 负载估算：0.14%

**DroneCAN 节点：**
- Node 10: OK, OPERATIONAL, uptime 209s, 在线
- Node 11: OK, OPERATIONAL, uptime 219s, 在线
- Node 12: ERROR, OPERATIONAL, uptime 229s, 在线

| 状态 | 检查项 | 实测 | 判据 |
| --- | --- | --- | --- |
| ✅ 通过 | CAN 帧率 (`can_frame_rate_hz`) | 13.2 帧/s | ≥ 5.0 帧/s |
| ✅ 通过 | CAN 错误帧 (`can_error_frames`) | 0 帧 | ≤ 0 帧 |
| ✅ 通过 | CAN 估算负载 (`can_bus_load_pct`) | 0.1 % | ≤ 60.0 % |
| ✅ 通过 | DroneCAN 在线节点 (`dronecan_nodes_online`) | 3 个 | ≥ 3 个 |
| ❌ 失败 | DroneCAN 异常节点 (`dronecan_unhealthy_nodes`) | 1 个 | ≤ 0 个 |
| ✅ 通过 | DroneCAN 解码错误 (`dronecan_decode_errors`) | 0 次 | ≤ 0 次 |

**其他测量：**
- CAN 帧数: 130 帧
- CAN ID 数量: 5 个
- DroneCAN 节点总数: 3 个

[原始数据](can.log)

---

由 mavlink-report 0.1.0 生成。只读分析，不向飞控发送任何指令。

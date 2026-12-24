"""Render analysis results as self-contained HTML, Markdown and JSON."""

from __future__ import annotations

import html
import json
from datetime import datetime
from functools import lru_cache
from importlib import resources
from pathlib import Path
from urllib.parse import quote

from .charts import line_chart_svg
from .metrics import METRICS, format_metric
from .models import AnalysisReport, CanSummary, CheckResult, MavlinkSummary

STATUS_LABELS = {
    "pass": "通过",
    "warn": "警告",
    "fail": "失败",
    "skip": "跳过",
    "info": "未检查",
}
MD_ICONS = {"pass": "✅", "warn": "⚠️", "fail": "❌", "skip": "⏭️", "info": "ℹ️"}

SECTION_LABELS = {"mavlink": "MAVLink", "can": "CAN"}
SECTION_TITLES = {"mavlink": "MAVLink 遥测", "can": "CAN 总线"}
SECTION_BADGES = {"mavlink": "MAV", "can": "CAN"}
SECTION_COLORS = {"mavlink": "#3b82f6", "can": "#f59e0b"}
SECTION_KIND = {
    "live": "实时采集",
    "file": "离线文件",
    "demo": "模拟演示",
}


@lru_cache(maxsize=1)
def _css() -> str:
    return (
        resources.files("mavlink_report")
        .joinpath("resources/report.css")
        .read_text(encoding="utf-8")
    )


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _format_datetime(value: str) -> str:
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.strftime("%Y-%m-%d %H:%M:%S %z").strip()
    except ValueError:
        return value


def _format_seconds(value: float | int | None) -> str:
    if value is None:
        return "—"
    value = float(value)
    if value == 0:
        return "0 s"
    if value >= 1.0:
        return f"{value:.3g} s"
    if value >= 1e-3:
        return f"{value * 1e3:.3g} ms"
    if value >= 1e-6:
        return f"{value * 1e6:.3g} µs"
    return f"{value * 1e9:.3g} ns"


def _safe_href(value: str) -> str:
    return quote(value, safe="/._-")


def _format_bitrate(value: int | None) -> str:
    if not value:
        return "—"
    if value >= 1_000_000:
        return f"{value / 1_000_000:.4g} Mbit/s"
    if value >= 1_000:
        return f"{value / 1_000:.4g} kbit/s"
    return f"{value} bit/s"


def _pill(status: str) -> str:
    label = STATUS_LABELS.get(status, status)
    return f'<span class="pill {_esc(status)}">{_esc(label)}</span>'


def _status_color(status: str) -> str:
    return {
        "pass": "#34d399",
        "warn": "#fbbf24",
        "fail": "#f87171",
        "skip": "#94a3b8",
        "info": "#94a3b8",
    }.get(status, "#94a3b8")


def _overall_summary(report: AnalysisReport) -> str:
    counts = report.counts()
    if report.overall == "fail":
        return f"{counts['fail']} 项失败，{counts['warn']} 项警告"
    if report.overall == "warn":
        return f"{counts['warn']} 项警告，{counts['pass']} 项通过"
    if report.overall == "pass":
        text = f"{counts['pass']} 项通过"
        if counts["skip"]:
            text += f"，{counts['skip']} 项跳过"
        return text
    if report.overall == "skip":
        return f"{counts['skip']} 项检查无法判定"
    return "未配置检查项"


def _section_verdict(report: AnalysisReport, section: str) -> str:
    statuses = [check.status for check in report.section_checks(section)]
    for status in ("fail", "warn", "pass", "skip"):
        if status in statuses:
            return status
    return "info"


def _section_source(report: AnalysisReport, section: str) -> str:
    return report.source_labels.get(section, SECTION_LABELS.get(section, section))


def _section_kind(report: AnalysisReport, section: str) -> str:
    return SECTION_KIND.get(report.source_kind.get(section, ""), "—")


def _friendly_vehicle(value: str) -> str:
    if not value:
        return "—"
    if value.startswith("MAV_TYPE_"):
        value = value[len("MAV_TYPE_"):]
    return value.replace("_", " ").title()


def _friendly_autopilot(value: str) -> str:
    if not value:
        return "—"
    if value.startswith("MAV_AUTOPILOT_"):
        value = value[len("MAV_AUTOPILOT_"):]
    return {
        "ARDUPILOTMEGA": "ArduPilot Mega",
        "PX4": "PX4",
        "INVALID": "Invalid",
    }.get(value, value.replace("_", " ").title())


def _friendly_state(value: str) -> str:
    if not value:
        return "—"
    if value.startswith("MAV_STATE_"):
        value = value[len("MAV_STATE_"):]
    return value.replace("_", " ").title()


def _finding_items(report: AnalysisReport) -> list[CheckResult]:
    return [check for check in report.checks if check.status in {"fail", "warn"}]


def _skipped_items(report: AnalysisReport) -> list[CheckResult]:
    return [check for check in report.checks if check.status == "skip"]


def _render_findings_html(report: AnalysisReport) -> str:
    counts = report.counts()
    findings = _finding_items(report)
    skipped = _skipped_items(report)
    parts: list[str] = []
    if findings:
        parts.append('<div class="findings">')
        for check in findings:
            section = SECTION_LABELS.get(check.section, check.section)
            requirement = f" · 判据 {_esc(check.requirement)}" if check.requirement else ""
            parts.append(
                f'<a class="finding {_esc(check.status)}" href="#{_esc(check.section)}">'
                f"{_pill(check.status)}"
                "<div>"
                f'<div class="finding-title">{_esc(section)} · {_esc(check.label)}</div>'
                f'<div class="finding-detail">{_esc(check.message)}{requirement}</div>'
                "</div>"
                "</a>"
            )
        parts.append("</div>")
    elif counts["total"] == 0:
        parts.append(
            '<div class="callout neutral"><span class="mark">i</span>'
            "<div>配置中未设置自动检查项，本报告只展示采集指标和图表。</div></div>"
        )
    elif counts["skip"] and counts["pass"] == 0:
        parts.append(
            '<div class="callout warn"><span class="mark">!</span>'
            f"<div>所有 {counts['skip']} 项检查都无法判定，请检查消息是否发送。</div></div>"
        )
    elif counts["skip"]:
        parts.append(
            '<div class="callout pass"><span class="mark">✓</span>'
            f"<div>没有超限项；{counts['pass']} 项通过，{counts['skip']} 项因指标不可用而跳过。</div></div>"
        )
    else:
        parts.append(
            '<div class="callout pass"><span class="mark">✓</span>'
            f"<div>全部 {counts['pass']} 项检查通过。</div></div>"
        )
    if skipped:
        parts.append(f'<details class="skipped"><summary>查看 {len(skipped)} 项跳过的检查</summary><ul>')
        for check in skipped:
            section = SECTION_LABELS.get(check.section, check.section)
            parts.append(
                f"<li>{_esc(section)} · {_esc(check.label)} — {_esc(check.message)}</li>"
            )
        parts.append("</ul></details>")
    return "".join(parts)


def _render_warnings_html(report: AnalysisReport) -> str:
    parts: list[str] = []
    if any(kind == "demo" for kind in report.source_kind.values()):
        parts.append(
            '<div class="callout info"><span class="mark">i</span>'
            "<div><b>模拟数据：</b>本报告使用内置模拟 MAVLink 遥测和 DroneCAN/CAN 数据生成，"
            "不代表真实飞行器或设备状态。</div></div>"
        )
    if report.warnings:
        items = "".join(f"<li>{_esc(item)}</li>" for item in report.warnings)
        parts.append(
            '<div class="callout warn"><span class="mark">!</span>'
            f'<div><b>采集提示：</b><ul style="margin:4px 0 0;padding-left:18px">{items}</ul></div></div>'
        )
    return "".join(parts)


def _render_capture_html(report: AnalysisReport) -> str:
    sources = []
    for section in ("mavlink", "can"):
        if report.source_labels.get(section):
            sources.append(f"{SECTION_LABELS[section]}（{_section_kind(report, section)}）")
    facts = [
        ("设备", _esc(report.meta.device or "—"), False),
        ("操作员", _esc(report.meta.operator or "—"), False),
        ("采集时间", _esc(_format_datetime(report.captured_at)), False),
        ("报告生成", _esc(_format_datetime(report.generated_at)), False),
        ("数据源", " · ".join(sources) or "—", False),
        ("工具", f"mavlink-report {_esc(report.tool_version)}", True),
    ]
    parts = ['<div class="facts">']
    for label, value, mono in facts:
        css = ' class="value mono"' if mono else ""
        parts.append(f'<div class="fact"><dt>{_esc(label)}</dt><dd{css}>{value}</dd></div>')
    parts.append("</div>")
    return "".join(parts)


def _check_table_html(checks: list[CheckResult]) -> str:
    if not checks:
        return ""
    parts = [
        '<div class="subhead">检查结果</div>',
        '<div class="table-wrap"><table class="check-table">',
        "<thead><tr><th>检查项</th><th>实测</th><th>判据</th><th>结果</th></tr></thead>",
        "<tbody>",
    ]
    for check in checks:
        formatted = format_metric(check.metric, check.value)
        parts.append(
            f'<tr class="check-row {_esc(check.status)}" title="{_esc(check.message)}">'
            "<td>"
            f'<span class="check-name">{_esc(check.label)}</span>'
            f'<code class="metric-key">{_esc(check.metric)}</code>'
            "</td>"
            f'<td class="value value-cell">{_esc(formatted)}</td>'
            f'<td class="requirement">{_esc(check.requirement)}</td>'
            f"<td>{_pill(check.status)}</td>"
            "</tr>"
        )
    parts.append("</tbody></table></div>")
    return "".join(parts)


def _other_metrics_html(report: AnalysisReport, section: str) -> str:
    checked = {check.metric for check in report.section_checks(section)}
    keys = [
        key
        for key, definition in METRICS.items()
        if definition.section == section and key in report.metrics and key not in checked
    ]
    if not keys:
        return ""
    parts = ['<div class="subhead">其他测量</div><div class="metric-grid">']
    for key in keys:
        definition = METRICS[key]
        parts.append(
            '<div class="metric-chip">'
            f'<div class="label">{_esc(definition.label)}</div>'
            f'<span class="value">{_esc(format_metric(key, report.metrics[key]))}</span>'
            "</div>"
        )
    parts.append("</div>")
    return "".join(parts)


def _chart_cards_html(report: AnalysisReport, section: str) -> str:
    if section == "mavlink" and report.mavlink is not None:
        definitions = [
            ("消息频率", "message_rate_hz", "消息/s", "#2563eb", True),
            ("电池电压", "battery_voltage_v", "V", "#0e9f6e", False),
            ("GPS 卫星数", "gps_satellites", "颗", "#d97706", True),
            ("CPU 负载", "cpu_load_pct", "%", "#7c3aed", True),
        ]
        timeline = report.mavlink.timeline
    elif section == "can" and report.can is not None:
        definitions = [
            ("CAN 帧率", "frame_rate_hz", "帧/s", "#d97706", True),
            ("CAN 估算负载", "bus_load_pct", "%", "#dc2626", True),
        ]
        timeline = report.can.timeline
    else:
        return ""
    cards: list[str] = []
    for title, key, unit, color, zero_based in definitions:
        points = [(row.get("t", 0), row.get(key)) for row in timeline]
        svg = line_chart_svg(
            points,
            label=title,
            y_label=unit,
            color=color,
            width=520,
            height=222,
            y_minimum=0.0 if zero_based else None,
        )
        if not svg:
            continue
        cards.append(
            '<div class="chart-card">'
            f"<h3>{_esc(title)}</h3>{svg}</div>"
        )
    if not cards:
        return ""
    return '<div class="chart-grid">' + "".join(cards) + "</div>"


def _status_text_html(summary: MavlinkSummary) -> str:
    if not summary.status_texts:
        return ""
    parts = [
        '<div class="subhead">状态文本（警告 / 错误）</div>',
        '<div class="table-wrap"><table class="check-table">',
        "<thead><tr><th>时间</th><th>级别</th><th>内容</th></tr></thead><tbody>",
    ]
    for item in summary.status_texts[:100]:
        css = "fail" if item.severity <= 3 else "warn"
        severity = item.severity_name.replace("MAV_SEVERITY_", "")
        parts.append(
            "<tr>"
            f'<td class="value">{_esc(_format_seconds(item.time_s))}</td>'
            f'<td><span class="pill {css}">{_esc(severity)}</span></td>'
            f"<td>{_esc(item.text)}</td>"
            "</tr>"
        )
    parts.append("</tbody></table></div>")
    if len(summary.status_texts) > 100:
        parts.append(
            f'<div class="chart-caption">仅显示前 100 条，共 {len(summary.status_texts)} 条。</div>'
        )
    return "".join(parts)


def _message_types_html(summary: MavlinkSummary) -> str:
    if not summary.messages_by_type:
        return ""
    items = sorted(summary.messages_by_type.items(), key=lambda item: (-item[1], item[0]))[:12]
    parts = ['<div class="subhead">消息类型（Top 12）</div><div class="metric-grid">']
    for message_type, count in items:
        parts.append(
            '<div class="metric-chip">'
            f'<div class="label">{_esc(message_type)}</div>'
            f'<span class="value">{count} 条</span>'
            "</div>"
        )
    parts.append("</div>")
    return "".join(parts)


def _can_ids_html(summary: CanSummary) -> str:
    if not summary.top_ids:
        return ""
    parts = [
        '<div class="subhead">CAN ID（Top 12）</div>',
        '<div class="table-wrap"><table class="check-table">',
        "<thead><tr><th>CAN ID</th><th>扩展帧</th><th>数量</th><th>频率</th><th>DLC</th><th>示例数据</th></tr></thead><tbody>",
    ]
    for item in summary.top_ids[:12]:
        parts.append(
            "<tr>"
            f'<td class="value">0x{_esc(f"{item.identifier:X}")}</td>'
            f"<td>{'是' if item.extended else '否'}</td>"
            f'<td class="value">{item.count}</td>'
            f'<td class="value">{item.rate_hz:.2f} 帧/s</td>'
            f'<td class="value">{item.dlc}</td>'
            f'<td class="value">{_esc(item.sample_data or "—")}</td>'
            "</tr>"
        )
    parts.append("</tbody></table></div>")
    return "".join(parts)


def _dronecan_html(summary: CanSummary) -> str:
    if summary.dronecan is None or not summary.dronecan.nodes:
        return ""
    parts = [
        '<div class="subhead">DroneCAN 节点</div>',
        '<div class="table-wrap"><table class="check-table">',
        "<thead><tr><th>Node</th><th>健康</th><th>模式</th><th>运行时间</th><th>最后出现</th><th>在线</th></tr></thead><tbody>",
    ]
    for node in summary.dronecan.nodes:
        health_status = {0: "pass", 1: "warn"}.get(node.health, "fail")
        parts.append(
            "<tr>"
            f'<td class="value">{node.node_id}</td>'
            f'<td><span class="pill {health_status}">{_esc(node.health_name)}</span></td>'
            f"<td>{_esc(node.mode_name)}</td>"
            f'<td class="value">{_format_seconds(node.uptime_s)}</td>'
            f'<td class="value">{_format_seconds(node.last_seen_s)}</td>'
            f"<td>{'是' if node.online else '否'}</td>"
            "</tr>"
        )
    parts.append("</tbody></table></div>")
    return "".join(parts)


def _render_source_html(report: AnalysisReport, section: str) -> str:
    summary = report.mavlink if section == "mavlink" else report.can
    if summary is None:
        return ""
    color = SECTION_COLORS[section]
    checks = report.section_checks(section)
    verdict = _section_verdict(report, section)
    chips: list[str] = [_section_kind(report, section)]
    if section == "mavlink" and isinstance(summary, MavlinkSummary):
        chips.extend(
            [
                f"{summary.message_count} 条消息",
                f"消息频率 {summary.message_rate_hz:.2f} Hz"
                if summary.message_rate_hz is not None
                else "消息频率 —",
                f"心跳 {summary.heartbeat_hz:.3f} Hz"
                if summary.heartbeat_hz is not None
                else "心跳 —",
                f"丢失率 {summary.seq_loss_pct:.2f}%"
                if summary.seq_loss_pct is not None
                else "丢失率 —",
            ]
        )
    elif section == "can" and isinstance(summary, CanSummary):
        chips.extend(
            [
                f"{summary.frame_count} 帧",
                f"波特率 {_format_bitrate(summary.bitrate_bps)}",
                f"帧率 {summary.frame_rate_hz:.2f} 帧/s"
                if summary.frame_rate_hz is not None
                else "帧率 —",
                f"{summary.unique_ids} 个 ID",
                f"负载 {summary.bus_load_pct:.2f}%"
                if summary.bus_load_pct is not None
                else "负载 —",
            ]
        )
    parts = [
        f'<article class="channel card" id="{section}" style="--ch:{color}">',
        f'<div class="channel-accent" style="background:{color}"></div>',
        '<div class="channel-head">',
        "<div>",
        '<div class="channel-title-row">',
        f'<span class="ch-badge">{SECTION_BADGES[section]}</span>'
        f"<h2>{SECTION_TITLES[section]}</h2>",
        "</div>",
        f'<p class="channel-desc source-path">数据来源：{_esc(_section_source(report, section))}'
        f" · {_section_kind(report, section)}</p>",
        '<div class="chip-row">',
    ]
    parts.extend(f'<span class="chip">{_esc(chip)}</span>' for chip in chips)
    parts.append("</div></div>")
    parts.append(f"<div>{_pill(verdict)}</div>")
    parts.append("</div>")

    if section == "mavlink" and isinstance(summary, MavlinkSummary):
        facts = [
            ("主系统", f"{summary.primary_system} / {summary.primary_component}"
             if summary.primary_system is not None else "—"),
            ("载具类型", _friendly_vehicle(summary.vehicle_type)),
            ("自动驾驶仪", _friendly_autopilot(summary.autopilot)),
            ("系统状态", _friendly_state(summary.system_status)),
            ("数据时长", _format_seconds(summary.duration_s)),
            ("系统 / 组件", f"{summary.system_count} / {summary.component_count}"),
        ]
        parts.append('<div class="facts source-facts">')
        for label, value in facts:
            parts.append(
                f'<div class="fact"><dt>{_esc(label)}</dt><dd>{_esc(value)}</dd></div>'
            )
        parts.append("</div>")

    parts.append(_chart_cards_html(report, section))
    if section == "mavlink":
        parts.append(
            '<div class="chart-caption">消息丢失率根据每个 system/component 的 8-bit MAVLink '
            "序号缺口估算，不包含从未到达的首帧。</div>"
        )
    else:
        parts.append(
            '<div class="chart-caption">CAN 负载为基于帧位数与标称波特率的估算值，'
            "不计位填充和 CAN FD 数据段波特率。</div>"
        )
    parts.append(_check_table_html(checks))
    parts.append(_other_metrics_html(report, section))
    if section == "mavlink" and isinstance(summary, MavlinkSummary):
        parts.append(_status_text_html(summary))
        parts.append(_message_types_html(summary))
    elif section == "can" and isinstance(summary, CanSummary):
        parts.append(_can_ids_html(summary))
        parts.append(_dronecan_html(summary))

    raw_file = report.source_files.get(section)
    foo = []
    if raw_file:
        link_label = "原始 MAVLink tlog" if section == "mavlink" else "原始 CAN 日志"
        foo.append(f'<a href="{_esc(_safe_href(raw_file))}">{link_label}</a>')
    parts.append('<div class="channel-footer">')
    parts.append(
        f'<div class="settings-line"><span class="k">数据源</span>'
        f'{_esc(_section_source(report, section))}</div>'
    )
    if foo:
        parts.append('<div class="file-links">' + "".join(foo) + "</div>")
    parts.append("</div>")
    parts.append("</article>")
    return "".join(parts)


def render_html(report: AnalysisReport) -> str:
    counts = report.counts()
    status = report.overall if report.overall in STATUS_LABELS else "info"
    status_label = STATUS_LABELS[status]
    generated = _format_datetime(report.generated_at)
    document_title = f"{report.meta.title} · MAVLink Report"
    simulated = any(kind == "demo" for kind in report.source_kind.values())

    meta_chips: list[str] = []
    if report.meta.device:
        meta_chips.append(
            f'<span class="meta-chip"><span class="k">设备</span>{_esc(report.meta.device)}</span>'
        )
    if report.meta.operator:
        meta_chips.append(
            f'<span class="meta-chip"><span class="k">操作员</span>{_esc(report.meta.operator)}</span>'
        )
    meta_chips.append(
        f'<span class="meta-chip"><span class="k">数据源</span>{counts["sources"]}</span>'
    )
    if simulated:
        meta_chips.append('<span class="sim-tag">模拟数据</span>')

    nav_parts: list[str] = []
    for section in ("mavlink", "can"):
        if (section == "mavlink" and report.mavlink is not None) or (
            section == "can" and report.can is not None
        ):
            verdict = _section_verdict(report, section)
            nav_parts.append(
                f'<a class="channel-pill" href="#{section}">'
                f'<span class="dot" style="background:{SECTION_COLORS[section]}"></span>'
                f'<span class="name">{_esc(SECTION_TITLES[section])}</span>'
                f'<span class="mini" style="color:{_status_color(verdict)}">'
                f"{_esc(STATUS_LABELS.get(verdict, verdict))}</span></a>"
            )
    nav_html = (
        '<nav class="channel-nav" aria-label="数据源导航">' + "".join(nav_parts) + "</nav>"
        if nav_parts
        else ""
    )
    counts_html = "".join(
        f'<div class="count"><b>{counts[key]}</b><span>{STATUS_LABELS[key]}</span></div>'
        for key in ("pass", "warn", "fail", "skip")
    )
    brand_svg = (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" '
        'aria-hidden="true"><rect x="2.5" y="4" width="19" height="15" rx="3"/>'
        '<path d="M4.5 14l3-4 2.5 6 3-9 2.5 7 2-3h3"/></svg>'
    )
    notes_html = (
        f'<p class="hero-note">{_esc(report.meta.notes)}</p>'
        if report.meta.notes
        else ""
    )
    footer_links = [
        '<a href="report.md">Markdown</a>',
        '<a href="report.json">JSON</a>',
        '<a href="capture.json">采集元数据</a>',
    ]
    section_html = "".join(
        _render_source_html(report, section)
        for section in ("mavlink", "can")
        if (section == "mavlink" and report.mavlink is not None)
        or (section == "can" and report.can is not None)
    )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="generator" content="mavlink-report {_esc(report.tool_version)}">
<title>{_esc(document_title)}</title>
<style>{_css()}</style>
</head>
<body>
<div class="page">
  <header class="hero">
    <div class="hero-grid">
      <div>
        <div class="eyebrow">
          <span class="brand-mark">{brand_svg}</span>
          <span>MAVLink Report</span>
          <span>·</span>
          <span>{_esc(generated)}</span>
        </div>
        <h1>{_esc(report.meta.title)}</h1>
        <div class="meta-row">{''.join(meta_chips)}</div>
        {notes_html}
      </div>
      <aside class="verdict-card {status}">
        <div class="verdict-label">总体结论</div>
        <div class="verdict-value">{_esc(status_label)}</div>
        <div class="verdict-sub">{_esc(_overall_summary(report))} · 共 {counts['total']} 项检查</div>
        <div class="counts">{counts_html}</div>
      </aside>
    </div>
    {nav_html}
  </header>

  {_render_warnings_html(report)}

  <section class="section" id="findings">
    <div class="section-head">
      <div>
        <div class="section-kicker">Findings</div>
        <h2 class="section-title">关键发现</h2>
      </div>
      <div class="section-sub">按配置顺序列出警告、失败与跳过项</div>
    </div>
    {_render_findings_html(report)}
  </section>

  <section class="section" id="capture">
    <div class="section-head">
      <div>
        <div class="section-kicker">Capture</div>
        <h2 class="section-title">采集信息</h2>
      </div>
    </div>
    <div class="card panel">{_render_capture_html(report)}</div>
  </section>

  <section class="section" id="sources">
    <div class="section-head">
      <div>
        <div class="section-kicker">Sources</div>
        <h2 class="section-title">数据源分析</h2>
      </div>
      <div class="section-sub">MAVLink 链路、DroneCAN 节点与 CAN 总线状态</div>
    </div>
    {section_html}
  </section>

  <footer>
    <div>由 mavlink-report {_esc(report.tool_version)} 生成 · 只读分析，不向飞控发送任何指令。</div>
    <div class="footer-links">{''.join(footer_links)}</div>
  </footer>
</div>
</body>
</html>
"""


def _md_escape(value: object) -> str:
    text = str(value).replace("\r\n", "\n").replace("\r", "\n").replace("\n", " ")
    text = text.replace("\\", "\\\\")
    for char in ("|", "*", "_", "`", "[", "]"):
        text = text.replace(char, "\\" + char)
    return text.replace("<", "&lt;").replace(">", "&gt;")


def _md_check_table(checks: list[CheckResult]) -> list[str]:
    if not checks:
        return []
    lines = [
        "| 状态 | 检查项 | 实测 | 判据 |",
        "| --- | --- | --- | --- |",
    ]
    for check in checks:
        lines.append(
            f"| {MD_ICONS.get(check.status, 'ℹ️')} {STATUS_LABELS.get(check.status, check.status)} "
            f"| {_md_escape(check.label)} (`{check.metric}`) "
            f"| {_md_escape(format_metric(check.metric, check.value))} "
            f"| {_md_escape(check.requirement)} |"
        )
    return lines


def render_markdown(report: AnalysisReport) -> str:
    counts = report.counts()
    lines = [
        f"# {_md_escape(report.meta.title)}",
        "",
        f"**总体结论：** {MD_ICONS.get(report.overall, 'ℹ️')} "
        f"{STATUS_LABELS.get(report.overall, report.overall)} — {_md_escape(_overall_summary(report))}"
        f"（共 {counts['total']} 项检查）",
        "",
        f"- **设备**：{_md_escape(report.meta.device or '—')}",
        f"- **操作员**：{_md_escape(report.meta.operator or '—')}",
        f"- **采集时间**：{_format_datetime(report.captured_at)}",
        f"- **报告生成**：{_format_datetime(report.generated_at)}",
        "- **HTML 报告**：[report.html](report.html)",
    ]
    if report.meta.notes:
        lines.extend(["", f"> {_md_escape(report.meta.notes)}"])
    if any(kind == "demo" for kind in report.source_kind.values()):
        lines.extend(
            [
                "",
                "> **模拟数据：** 本报告使用内置模拟 MAVLink 遥测和 DroneCAN/CAN 数据生成，"
                "不代表真实设备状态。",
            ]
        )
    if report.warnings:
        lines.extend(["", "**采集提示：**"])
        lines.extend(f"- {_md_escape(item)}" for item in report.warnings)
    findings = _finding_items(report)
    lines.extend(["", "## 关键发现", ""])
    if findings:
        for check in findings:
            section = SECTION_LABELS.get(check.section, check.section)
            lines.append(
                f"- {MD_ICONS.get(check.status, 'ℹ️')} **{section} · {_md_escape(check.label)}** — "
                f"{_md_escape(check.message)}（判据：{_md_escape(check.requirement)}）"
            )
    elif counts["total"] == 0:
        lines.append("- 配置中未设置自动检查项。")
    elif counts["pass"]:
        lines.append(f"- ✅ 全部 {counts['pass']} 项检查通过。")
    else:
        lines.append(f"- ⏭️ {counts['skip']} 项检查无法判定。")
    skipped = _skipped_items(report)
    if skipped:
        lines.extend(["", f"**跳过的检查（{len(skipped)}）**"])
        lines.extend(
            f"- {SECTION_LABELS.get(check.section, check.section)} · "
            f"{_md_escape(check.label)} — {_md_escape(check.message)}"
            for check in skipped
        )
    lines.extend(
        [
            "",
            "## 采集信息",
            "",
            f"- **来源**：{_md_escape('；'.join(report.source_labels.values()) or '—')}",
            f"- **工具**：mavlink-report {report.tool_version}",
            "",
            "## 数据源分析",
        ]
    )
    for section in ("mavlink", "can"):
        if (section == "mavlink" and report.mavlink is None) or (
            section == "can" and report.can is None
        ):
            continue
        lines.extend(["", f"### {SECTION_TITLES[section]} — "
                      f"{MD_ICONS.get(_section_verdict(report, section), 'ℹ️')} "
                      f"{STATUS_LABELS.get(_section_verdict(report, section), '')}"])
        lines.append("")
        lines.append(f"来源：{_md_escape(_section_source(report, section))}（{_section_kind(report, section)}）")
        if section == "mavlink" and report.mavlink is not None:
            summary = report.mavlink
            lines.extend(
                [
                    "",
                    f"- 主系统：{summary.primary_system} / {summary.primary_component}",
                    f"- 载具类型：{_md_escape(_friendly_vehicle(summary.vehicle_type))}",
                    f"- 自动驾驶仪：{_md_escape(_friendly_autopilot(summary.autopilot))}",
                    f"- 系统状态：{_md_escape(_friendly_state(summary.system_status))}",
                    f"- 消息：{summary.message_count} 条 / {summary.duration_s:.2f} s"
                    + (
                        f" / {summary.message_rate_hz:.2f} Hz"
                        if summary.message_rate_hz is not None
                        else ""
                    ),
                ]
            )
            if summary.status_texts:
                lines.extend(["", "**状态文本：**"])
                lines.extend(
                    f"- `{item.time_s:.2f}s` {_md_escape(item.severity_name.replace('MAV_SEVERITY_', ''))}: "
                    f"{_md_escape(item.text)}"
                    for item in summary.status_texts[:20]
                )
        elif section == "can" and report.can is not None:
            summary = report.can
            lines.extend(
                [
                    "",
                    f"- 帧数：{summary.frame_count}，唯一 ID：{summary.unique_ids}",
                    f"- 波特率：{_format_bitrate(summary.bitrate_bps)}",
                    f"- 负载估算：{summary.bus_load_pct:.2f}%"
                    if summary.bus_load_pct is not None
                    else "- 负载估算：—",
                ]
            )
            if summary.dronecan and summary.dronecan.nodes:
                lines.extend(["", "**DroneCAN 节点：**"])
                lines.extend(
                    f"- Node {node.node_id}: {node.health_name}, {node.mode_name}, "
                    f"uptime {node.uptime_s}s, {'在线' if node.online else '离线'}"
                    for node in summary.dronecan.nodes
                )
        lines.extend(["", *_md_check_table(report.section_checks(section))])
        checked = {check.metric for check in report.section_checks(section)}
        other_keys = [
            key
            for key, definition in METRICS.items()
            if definition.section == section and key in report.metrics and key not in checked
        ]
        if other_keys:
            lines.extend(["", "**其他测量：**"])
            lines.extend(
                f"- {METRICS[key].label}: {format_metric(key, report.metrics[key])}"
                for key in other_keys
            )
        raw_file = report.source_files.get(section)
        if raw_file:
            lines.extend(["", f"[原始数据]({_safe_href(raw_file)})"])
    lines.extend(
        [
            "",
            "---",
            "",
            f"由 mavlink-report {report.tool_version} 生成。只读分析，不向飞控发送任何指令。",
        ]
    )
    return "\n".join(lines) + "\n"


def render_json(report: AnalysisReport) -> str:
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n"


def write_report_files(report: AnalysisReport, out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "html": out / "report.html",
        "markdown": out / "report.md",
        "json": out / "report.json",
    }
    files["html"].write_text(render_html(report), encoding="utf-8")
    files["markdown"].write_text(render_markdown(report), encoding="utf-8")
    files["json"].write_text(render_json(report), encoding="utf-8")
    return files

from __future__ import annotations

import json
import re
from pathlib import Path

from mavlink_report.analysis import analyze_bundle
from mavlink_report.config import load_builtin_config
from mavlink_report.pipeline import demo_bundle
from mavlink_report.report import render_html, render_json, render_markdown, write_report_files
from mavlink_report.storage import load_bundle_meta, save_bundle_meta


def test_html_report_is_self_contained(demo_report) -> None:
    report, _, _ = demo_report
    html_text = render_html(report)
    assert html_text.startswith("<!doctype html>")
    assert 'lang="zh-CN"' in html_text
    assert "MAVLink / DroneCAN 链路巡检" in html_text
    assert "关键发现" in html_text
    assert "MAVLink 遥测" in html_text
    assert "CAN 总线" in html_text
    assert "DroneCAN 节点" in html_text
    assert "Critical" not in html_text
    assert "chart-card" in html_text
    assert "data:image" not in html_text
    assert "report.css" not in html_text
    assert "<script" not in html_text.lower()
    assert "<link" not in html_text.lower()
    assert not re.search(r'src="https?://', html_text)
    assert 'href="mavlink.tlog"' in html_text
    assert 'href="can.log"' in html_text
    assert 'href="report.json"' in html_text
    assert "原始 MAVLink tlog" in html_text
    assert "DroneCAN 异常节点" in html_text
    assert "MAVLink 遥测" in html_text
    assert "模拟数据" in html_text


def test_markdown_report(demo_report) -> None:
    report, _, _ = demo_report
    markdown = render_markdown(report)
    assert markdown.startswith("# MAVLink / DroneCAN 链路巡检")
    assert "**总体结论：** ❌ 失败" in markdown
    assert "## 关键发现" in markdown
    assert "MAVLink · 估计消息丢失率" in markdown
    assert "CAN · DroneCAN 异常节点" in markdown
    assert "### MAVLink 遥测 — ⚠️ 警告" in markdown
    assert "### CAN 总线 — ❌ 失败" in markdown
    assert "| 状态 | 检查项 | 实测 | 判据 |" in markdown
    assert "| 心跳频率 (`heartbeat_hz`)" in markdown
    assert "[原始数据](mavlink.tlog)" in markdown
    assert "只读分析" in markdown


def test_json_report(demo_report) -> None:
    report, _, _ = demo_report
    data = json.loads(render_json(report))
    assert data["schema_version"] == 1
    assert data["overall"] == "fail"
    assert data["summary"] == {
        "sources": 2,
        "checks": 15,
        "pass": 13,
        "warn": 1,
        "fail": 1,
        "skip": 0,
    }
    assert data["sources"]["mavlink"]["kind"] == "demo"
    assert data["sources"]["can"]["file"] == "can.log"
    assert len(data["checks"]) == 15
    assert data["mavlink"]["message_count"] == 81
    assert data["can"]["frame_count"] == 130
    assert data["can"]["dronecan"]["nodes_seen"] == 3
    assert "timeline" not in data["mavlink"]


def test_write_report_files(demo_report, tmp_path: Path) -> None:
    report, _, _ = demo_report
    files = write_report_files(report, tmp_path)
    assert files["html"].name == "report.html"
    assert files["markdown"].name == "report.md"
    assert files["json"].name == "report.json"
    for path in files.values():
        assert path.is_file()
        assert path.read_text(encoding="utf-8")


def test_html_and_markdown_escape_user_text(tmp_path: Path) -> None:
    config = load_builtin_config("demo")
    config.report.title = "<script>alert('title')</script>"
    config.report.device = "<img src=x onerror=alert(1)>"
    config.report.notes = "<b>notes</b>"
    demo_bundle(config, tmp_path)
    meta = load_bundle_meta(tmp_path)
    assert meta.mavlink is not None
    meta.mavlink.label = "<script>alert('source')</script>"
    save_bundle_meta(meta, tmp_path)
    report = analyze_bundle(tmp_path, config)
    html_text = render_html(report)
    assert "<script>alert('title')</script>" not in html_text
    assert "&lt;script&gt;alert(&#x27;title&#x27;)&lt;/script&gt;" in html_text
    assert "<img src=x onerror=alert(1)>" not in html_text
    assert "&lt;b&gt;notes&lt;/b&gt;" in html_text
    assert "&lt;script&gt;alert(&#x27;source&#x27;)&lt;/script&gt;" in html_text
    assert "<script" not in html_text.lower()
    markdown = render_markdown(report)
    assert "<script>" not in markdown
    assert "&lt;script&gt;" in markdown
    assert "<img src=x" not in markdown


def test_report_without_checks_is_info(tmp_path: Path) -> None:
    config = load_builtin_config("demo")
    config.checks = {}
    demo_bundle(config, tmp_path)
    report = analyze_bundle(tmp_path, config)
    assert report.overall == "info"
    html_text = render_html(report)
    assert "未配置检查项" in html_text
    assert "未检查" in html_text
    markdown = render_markdown(report)
    assert "配置中未设置自动检查项" in markdown

from __future__ import annotations

from pathlib import Path

import pytest

from mavlink_report.analysis import analyze_bundle
from mavlink_report.config import load_builtin_config
from mavlink_report.pipeline import demo_bundle


@pytest.fixture()
def demo_bundle_dir(tmp_path: Path):
    config = load_builtin_config("demo")
    demo_bundle(config, tmp_path)
    return tmp_path, config


@pytest.fixture()
def demo_report(demo_bundle_dir):
    path, config = demo_bundle_dir
    report = analyze_bundle(path, config)
    return report, path, config

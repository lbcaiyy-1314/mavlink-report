"""Dependency-free SVG line charts for telemetry timelines."""

from __future__ import annotations

import html
import math


def _nice_step(span: float, target_count: int = 5) -> float:
    if span <= 0 or not math.isfinite(span):
        return 1.0
    raw = span / max(1, target_count)
    magnitude = 10.0 ** math.floor(math.log10(raw))
    normalized = raw / magnitude
    if normalized <= 1.0:
        step = 1.0
    elif normalized <= 2.0:
        step = 2.0
    elif normalized <= 2.5:
        step = 2.5
    elif normalized <= 5.0:
        step = 5.0
    else:
        step = 10.0
    return step * magnitude


def _ticks(minimum: float, maximum: float, target_count: int = 5) -> tuple[list[float], float]:
    step = _nice_step(maximum - minimum, target_count)
    start = math.floor(minimum / step) * step
    stop = math.ceil(maximum / step) * step
    values: list[float] = []
    value = start
    for _ in range(1000):
        if value > stop + step * 0.5:
            break
        values.append(0.0 if abs(value) < step * 1e-9 else value)
        value += step
    return values, step


def _decimals_for_step(step: float) -> int:
    if step <= 0:
        return 0
    return max(0, int(math.ceil(-math.log10(step)))) if step < 1 else 0


def line_chart_svg(
    points: list[tuple[float, float | int | None]],
    *,
    label: str,
    y_label: str,
    color: str,
    width: int = 520,
    height: int = 230,
    y_minimum: float | None = None,
) -> str:
    """Render one time-series line chart. Returns an empty string for tiny data."""
    clean = [(float(x), float(y)) for x, y in points if y is not None]
    if len(clean) < 2:
        return ""
    clean.sort(key=lambda item: item[0])
    x_min = clean[0][0]
    x_max = clean[-1][0]
    if x_max <= x_min:
        x_max = x_min + 1.0
    ys = [item[1] for item in clean]
    y_min = min(ys)
    y_max = max(ys)
    y_span = y_max - y_min
    if y_span <= 0:
        y_span = max(1.0, abs(y_max) * 0.1)
        y_min -= y_span / 2.0
        y_max += y_span / 2.0
    else:
        padding = y_span * 0.10
        y_min -= padding
        y_max += padding
    if y_minimum is not None:
        y_min = float(y_minimum)

    left, right, top, bottom = 54.0, 14.0, 12.0, 34.0
    plot_width = width - left - right
    plot_height = height - top - bottom
    font = "system-ui, -apple-system, 'Segoe UI', sans-serif"
    grid = "#e6edf5"
    axis = "#cbd5e1"
    muted = "#64748b"

    x_ticks, x_step = _ticks(x_min, x_max, 5)
    y_ticks, y_step = _ticks(y_min, y_max, 4)
    x_decimals = _decimals_for_step(x_step)
    y_decimals = _decimals_for_step(y_step)

    def sx(value: float) -> float:
        return left + (value - x_min) / (x_max - x_min) * plot_width

    def sy(value: float) -> float:
        return top + (y_max - value) / (y_max - y_min) * plot_height

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{html.escape(label, quote=True)}" '
        'preserveAspectRatio="xMidYMid meet">',
        f"<title>{html.escape(label)}</title>",
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#ffffff"/>',
    ]
    for tick in x_ticks:
        px = sx(tick)
        if left - 0.1 <= px <= left + plot_width + 0.1:
            parts.append(
                f'<line x1="{px:.1f}" y1="{top:.1f}" x2="{px:.1f}" '
                f'y2="{top + plot_height:.1f}" stroke="{grid}" stroke-width="1"/>'
            )
            parts.append(
                f'<text x="{px:.1f}" y="{top + plot_height + 16:.1f}" fill="{muted}" '
                f'font-size="10.5" font-family="{font}" text-anchor="middle">'
                f"{tick:.{x_decimals}f}</text>"
            )
    for tick in y_ticks:
        py = sy(tick)
        if top - 0.1 <= py <= top + plot_height + 0.1:
            parts.append(
                f'<line x1="{left:.1f}" y1="{py:.1f}" x2="{left + plot_width:.1f}" '
                f'y2="{py:.1f}" stroke="{grid}" stroke-width="1"/>'
            )
            parts.append(
                f'<text x="{left - 7:.1f}" y="{py + 4:.1f}" fill="{muted}" '
                f'font-size="10.5" font-family="{font}" text-anchor="end">'
                f"{tick:.{y_decimals}f}</text>"
            )
    parts.append(
        f'<rect x="{left:.1f}" y="{top:.1f}" width="{plot_width:.1f}" '
        f'height="{plot_height:.1f}" fill="none" stroke="{axis}" stroke-width="1"/>'
    )
    parts.append(
        f'<text x="{left + plot_width / 2:.1f}" y="{height - 6:.1f}" fill="{muted}" '
        f'font-size="11" font-family="{font}" text-anchor="middle">时间 (s)</text>'
    )
    parts.append(
        f'<text x="13" y="{top + plot_height / 2:.1f}" fill="{muted}" '
        f'font-size="11" font-family="{font}" text-anchor="middle" '
        f'transform="rotate(-90 13 {top + plot_height / 2:.1f})">'
        f"{html.escape(y_label)}</text>"
    )
    path = " ".join(
        ("M" if index == 0 else "L") + f"{sx(x):.1f} {sy(y):.1f}"
        for index, (x, y) in enumerate(clean)
    )
    parts.append(
        f'<path d="{path}" fill="none" stroke="{html.escape(color, quote=True)}" '
        'stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>'
    )
    parts.append("</svg>")
    return "".join(parts)

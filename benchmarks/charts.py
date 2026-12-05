"""Static accuracy-against-cost scatter charts for benchmark reports."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Point:
    label: str
    group: str  # "dynamic" or "fixed"
    x: float
    y: float
    detail: str


LEGEND = (("dynamic", "Dynamic routing"), ("fixed", "Fixed pipelines"))


def scatter(points: list[Point], *, title: str, x_label: str, cost_axis: bool) -> str:
    width, height, left, right, top, bottom = 720, 420, 72, 170, 48, 64
    xs, ys = [point.x for point in points], [point.y for point in points]
    x_high = max(xs) * 1.15 or 1.0
    y_low = max(0.0, math.floor(min(ys) * 10) / 10 - 0.1)
    y_high = min(1.0, math.ceil(max(ys) * 10) / 10 + 0.1)

    def x(value: float) -> float:
        return left + value / x_high * (width - left - right)

    def y(value: float) -> float:
        return top + (y_high - value) / (y_high - y_low) * (height - top - bottom)

    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            'role="img" aria-labelledby="t d" font-family="system-ui, sans-serif">'
        ),
        f'<title id="t">{title}</title>',
        (
            '<desc id="d">Each point is one routing policy. Higher and further left '
            "is better.</desc>"
        ),
        (
            "<style>"
            ".bg{fill:#ffffff}.ink{fill:#191919}.muted{fill:#666666}"
            ".grid{stroke:#e5e5e5}.dynamic{fill:#257de0}.fixed{fill:#8c8c8c}"
            ".ring{stroke:#ffffff}"
            "@media (prefers-color-scheme: dark){.bg{fill:#191919}.ink{fill:#efefef}"
            ".muted{fill:#9c9c9c}.grid{stroke:#333333}.dynamic{fill:#338ced}"
            ".fixed{fill:#9c9c9c}.ring{stroke:#191919}}"
            "</style>"
        ),
        f'<rect class="bg" width="{width}" height="{height}"/>',
        (
            f'<text class="ink" x="{left}" y="28" font-size="16" font-weight="600">'
            f"{title}</text>"
        ),
    ]
    for step in range(6):
        value = y_low + (y_high - y_low) * step / 5
        parts.append(
            f'<line class="grid" x1="{left}" x2="{width - right}" '
            f'y1="{y(value):.1f}" y2="{y(value):.1f}" stroke-width="1"/>'
            f'<text class="muted" x="{left - 8}" y="{y(value) + 4:.1f}" '
            f'font-size="12" text-anchor="end">{value:.0%}</text>'
        )
    for step in range(5):
        value = x_high * step / 4
        text = f"{value:.6f}".rstrip("0").rstrip(".") if cost_axis else f"{value:.1f}"
        parts.append(
            f'<text class="muted" x="{x(value):.1f}" y="{height - bottom + 20}" '
            f'font-size="12" text-anchor="middle">{text}</text>'
        )
    parts.append(
        f'<text class="muted" x="{(left + width - right) / 2}" y="{height - 18}" '
        f'font-size="12" text-anchor="middle">{x_label}</text>'
        f'<text class="muted" font-size="12" text-anchor="middle" '
        f'transform="translate(18 {(top + height - bottom) / 2}) rotate(-90)">'
        "Accuracy on scored cases</text>"
    )
    # Policies that land within a few pixels share one mark and one label.
    merged: list[list[Point]] = []
    for point in points:
        for members in merged:
            first = members[0]
            if (
                first.group == point.group
                and abs(x(first.x) - x(point.x)) < 8
                and abs(y(first.y) - y(point.y)) < 8
            ):
                members.append(point)
                break
        else:
            merged.append([point])
    # Boxes (left, top, right, bottom) that a label must not cover: every marker,
    # then each label as it is placed.
    taken = [
        (x(m[0].x) - 8, y(m[0].y) - 8, x(m[0].x) + 8, y(m[0].y) + 8) for m in merged
    ]
    for members in merged:
        group, px, py = members[0].group, x(members[0].x), y(members[0].y)
        names = ", ".join(member.label for member in members)
        details = "; ".join(f"{member.label}: {member.detail}" for member in members)
        span = 6.5 * len(names)  # approximate width of 12px text
        candidates = [
            ("start", px + 10, py - 10),
            ("end", px - 10, py - 10),
            ("start", px + 10, py + 20),
            ("end", px - 10, py + 20),
        ]

        def box(
            anchor: str, lx: float, ly: float, span: float = span
        ) -> tuple[float, ...]:
            left_edge = lx - span if anchor == "end" else lx
            return (left_edge, ly - 12, left_edge + span, ly + 3)

        def fits(anchor: str, lx: float, ly: float) -> bool:
            a = box(anchor, lx, ly)
            return (
                left <= a[0]
                and a[2] <= width - right
                and not any(
                    a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
                    for b in taken
                )
            )

        anchor, label_x, label_y = next(
            (c for c in candidates if fits(*c)), candidates[0]
        )
        taken.append(box(anchor, label_x, label_y))
        parts.append(
            f'<circle class="{group} ring" cx="{px:.1f}" cy="{py:.1f}" r="6" '
            f'stroke-width="2"><title>{details}</title></circle>'
            f'<text class="ink" x="{label_x:.1f}" y="{label_y:.1f}" font-size="12" '
            f'text-anchor="{anchor}">{names}</text>'
        )
    legend_x = width - right + 24
    for row, (group, text) in enumerate(LEGEND):
        parts.append(
            f'<circle class="{group}" cx="{legend_x}" cy="{top + 12 + row * 22}" r="6"/>'
            f'<text class="ink" x="{legend_x + 12}" y="{top + 16 + row * 22}" '
            f'font-size="12">{text}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"

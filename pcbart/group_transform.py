"""Geometry shared by the canvas and inspector when editing a group.

Members keep their own layers and identities. A transform only changes their
positions and physical sizes, so saving or exporting still uses the ordinary
image and text paths.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Iterable

from .artboard import ImagePlacement, TextElement

__all__ = ["ElementSnapshot", "selection_bounds", "snapshot", "apply_transform"]

Element = ImagePlacement | TextElement


@dataclass(frozen=True)
class ElementSnapshot:
    """One live member and its geometry at the start of a gesture."""

    element: Element
    x_mm: float
    y_mm: float
    width_mm: float | None = None
    height_mm: float | None = None
    size_mm: float | None = None


def _unique(elements: Iterable[Element]) -> list[Element]:
    result: list[Element] = []
    seen: set[int] = set()
    for element in elements:
        if not isinstance(element, (ImagePlacement, TextElement)):
            raise TypeError("Groups can transform only image placements and text")
        if id(element) not in seen:
            seen.add(id(element))
            result.append(element)
    return result


@lru_cache(maxsize=512)
def _text_box(text: str, font: str) -> tuple[float, float, float, float] | None:
    """Ink bounds at a fixed reference size, relative to the text anchor.

    Measuring at one reference size makes the box scale continuously with the
    font size rather than jumping whenever the raster's rounded pixel size
    changes. Font selection and line-box anchoring come from the exporters.
    """
    from .text_render import render_text_mask

    rendered = render_text_mask(text, size_mm=1.0, family=font, px_per_mm=256.0)
    if rendered is None:
        return None
    width, height = rendered.size_mm
    cx, cy = rendered.centre_mm
    return (cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2)


def selection_bounds(
    elements: Iterable[Element], *, name: str = "", number: str = ""
) -> tuple[float, float, float, float] | None:
    """Return ``(min_x, min_y, max_x, max_y)`` in board millimetres.

    Images include their rotation. Text uses the same font and line-box
    anchor as the exporters, with the model's hit box as a fallback when a
    font cannot draw a line. Empty selections have no bounds.
    """
    points: list[tuple[float, float]] = []
    for element in _unique(elements):
        if isinstance(element, ImagePlacement):
            points.extend(element.corners())
            continue
        text = element.resolved_text(name=name, number=number)
        bounds = _text_box(text, element.font)
        if bounds is None:
            # Keep the model's picking estimate, but at a reference size so
            # even a tiny line still scales with the rest of its group.
            bounds = (0.0, 0.0, max(len(text), 1) * 0.62, 1.0)
        x0, y0, x1, y1 = bounds
        angle = math.radians(element.rotation_deg)
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            x, y = x * element.size_mm, y * element.size_mm
            points.append((
                element.x_mm + x * cos_a - y * sin_a,
                element.y_mm + x * sin_a + y * cos_a,
            ))
    if not points:
        return None
    return (
        min(x for x, _ in points), min(y for _, y in points),
        max(x for x, _ in points), max(y for _, y in points),
    )


def snapshot(elements: Iterable[Element]) -> tuple[ElementSnapshot, ...]:
    """Capture each distinct live member once before a gesture starts."""
    result: list[ElementSnapshot] = []
    for element in _unique(elements):
        if isinstance(element, ImagePlacement):
            result.append(ElementSnapshot(
                element, element.x_mm, element.y_mm,
                width_mm=element.width_mm, height_mm=element.height_mm,
            ))
        else:
            result.append(ElementSnapshot(
                element, element.x_mm, element.y_mm, size_mm=element.size_mm,
            ))
    return tuple(result)


def apply_transform(
    saved: Iterable[ElementSnapshot],
    *,
    scale: float = 1.0,
    origin: tuple[float, float] = (0.0, 0.0),
    offset: tuple[float, float] = (0.0, 0.0),
) -> None:
    """Apply a uniform scale and translation from the original geometry.

    Reusing the same snapshot on every mouse move avoids accumulated scale or
    rounding errors. The origin stays fixed before the offset is applied:
    ``p' = origin + (p - origin) * scale + offset``.
    """
    scale = float(scale)
    ox, oy = float(origin[0]), float(origin[1])
    dx, dy = float(offset[0]), float(offset[1])
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError("Group scale must be finite and positive")
    if not all(math.isfinite(value) for value in (ox, oy, dx, dy)):
        raise ValueError("Group origin and offset must be finite")
    for state in saved:
        element = state.element
        element.x_mm = ox + (state.x_mm - ox) * scale + dx
        element.y_mm = oy + (state.y_mm - oy) * scale + dy
        if isinstance(element, ImagePlacement):
            element.width_mm = state.width_mm * scale
            element.height_mm = state.height_mm * scale
        else:
            element.size_mm = state.size_mm * scale

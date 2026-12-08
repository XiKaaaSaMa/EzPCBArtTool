"""Exact binary pixel-cell areas, independent of Qt and file formats."""
from __future__ import annotations

import math
import numpy as np


def pixel_polygons(mask, px_per_mm: float, *, ink_is_dark=True, threshold=128):
    """Return centred Y-up complex polygons without filtering any ink cells.

    Equal horizontal runs are merged vertically before the integer-grid union.
    Unlike centre-based contour tracing this preserves one-pixel lines and dots.
    Only redundant collinear vertices are removed; no tolerance is applied.
    """
    from shapely import box, union_all
    from .geometry import normalize_complex_polygon
    from .vectorize import _as_grey_plane

    if not math.isfinite(px_per_mm) or px_per_mm <= 0:
        raise ValueError("px_per_mm 必须为有限正数")
    plane = _as_grey_plane(mask)
    if plane.ndim != 2:
        raise ValueError("图像掩膜必须是二维数组")
    ink = plane <= threshold if ink_is_dark else plane > threshold
    height, width = ink.shape
    rectangles = []
    active = {}
    for y, row in enumerate(ink):
        edges = np.diff(np.r_[False, row, False].astype(np.int8))
        runs = list(zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)))
        remaining = {}
        for x0, x1 in runs:
            key = (int(x0), int(x1))
            remaining[key] = active.pop(key, y)
        rectangles.extend((x0, top, x1, y) for (x0, x1), top in active.items())
        active = remaining
    rectangles.extend((x0, top, x1, height) for (x0, x1), top in active.items())
    if not rectangles:
        return []
    coords = np.asarray(rectangles)
    shape = union_all(box(*coords.T), grid_size=1.0).simplify(0)
    parts = [shape] if shape.geom_type == "Polygon" else list(shape.geoms)

    def ring(coords):
        return [((x - width / 2) / px_per_mm, (height / 2 - y) / px_per_mm)
                for x, y in list(coords)[:-1]]

    parts.sort(key=lambda p: (-p.area, p.bounds))
    return [normalize_complex_polygon(ring(p.exterior.coords),
                                     [ring(h.coords) for h in p.interiors])
            for p in parts]

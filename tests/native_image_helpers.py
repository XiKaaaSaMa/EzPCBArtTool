"""Independent native IMAGE geometry reader used by export acceptance tests."""
import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

def native_geometry(body):
    # Independent inverse of the local EDA model: normalize the template bbox,
    # scale to its frame, then apply layer-side XOR mirror and rotation.
    from math import radians, sin, cos
    paths = body['path']
    rings = []
    for path in paths:
        nums = [v for v in path if isinstance(v, (float, int))]
        rings.append(np.array(nums).reshape(-1, 2))
    points = np.concatenate(rings)
    low, high = points.min(axis=0), points.max(axis=0)
    angle = radians(body['angle']); c, s = cos(angle), sin(angle)
    reflect = (body['layerId'] in (2, 4, 6)) != body['mirror']
    positive, negative = [], []
    for ring in rings:
        q = (ring-low)/(high-low)*[body['width'], body['height']]
        q[:, 1] -= body['height']
        q = q @ np.array([[c, s], [-s, c]])
        if reflect: q[:, 0] *= -1
        q += [body['startX'], body['startY']]
        q *= .0254
        signed = sum(q[i-1, 0]*q[i, 1]-q[i, 0]*q[i-1, 1] for i in range(len(q)))/2
        (positive if signed < 0 else negative).append(Polygon(q))
    # Holes must only subtract from their containing solid, so nested islands survive.
    shapes = []
    for outer in positive:
        holes = [h for h in negative if outer.covers(h) and
                 not any(other.area < outer.area and other.covers(h) for other in positive)]
        shapes.append(outer.difference(unary_union(holes)))
    return unary_union(shapes)

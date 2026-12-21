import json
from functools import lru_cache
from itertools import pairwise
from math import cos, radians

from django.conf import settings

from .geometry import MILES_PER_DEGREE
from .stations import Point


BOUNDARY_MARGIN_MILES = 0.3


@lru_cache(maxsize=1)
def us_polygons():
    with (settings.BASE_DIR / "data" / "us-boundary.json").open(encoding="utf-8") as file:
        polygons = json.load(file)["coordinates"]
    result = []
    for exterior, *holes in polygons:
        lons, lats = zip(*exterior)
        result.append(((min(lons), min(lats), max(lons), max(lats)), exterior, holes))
    return result


def in_ring(point: Point, ring) -> bool:
    lon, lat = point
    inside = False
    for (x1, y1), (x2, y2) in pairwise(ring):
        if (y1 > lat) != (y2 > lat) and lon < x1 + (x2 - x1) * (lat - y1) / (y2 - y1):
            inside = not inside
    return inside


def near_ring(point: Point, ring, lon_margin: float, lat_margin: float, lon_scale: float) -> bool:
    lon, lat = point
    for (x1, y1), (x2, y2) in pairwise(ring):
        if not (min(x1, x2) - lon_margin <= lon <= max(x1, x2) + lon_margin
                and min(y1, y2) - lat_margin <= lat <= max(y1, y2) + lat_margin):
            continue
        x, y = (lon - x1) * lon_scale, lat - y1
        dx, dy = (x2 - x1) * lon_scale, y2 - y1
        length_squared = dx * dx + dy * dy
        fraction = max(0.0, min(1.0, (x * dx + y * dy) / length_squared)) if length_squared else 0.0
        if (x - fraction * dx) ** 2 + (y - fraction * dy) ** 2 <= lat_margin ** 2:
            return True
    return False


@lru_cache(maxsize=512)
def in_usa(point: Point) -> bool:
    lon, lat = point
    lon_scale = max(0.01, cos(radians(lat)))
    lat_margin = BOUNDARY_MARGIN_MILES / MILES_PER_DEGREE
    lon_margin = lat_margin / lon_scale
    for (west, south, east, north), exterior, holes in us_polygons():
        if west - lon_margin <= lon <= east + lon_margin and south - lat_margin <= lat <= north + lat_margin:
            if in_ring(point, exterior):
                return not any(in_ring(point, hole) for hole in holes)
            if near_ring(point, exterior, lon_margin, lat_margin, lon_scale):
                return True
    return False

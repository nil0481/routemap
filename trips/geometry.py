from dataclasses import dataclass
from itertools import pairwise
from math import asin, cos, hypot, radians, sin, sqrt

from .stations import Point, Station, StationIndex


EARTH_RADIUS_MILES = 3958.76
MILES_PER_DEGREE = EARTH_RADIUS_MILES * radians(1)
CORRIDOR_MILES = 10.0


def longitude_delta(start: float, finish: float) -> float:
    return (finish - start + 180) % 360 - 180


def distance_miles(start: Point, finish: Point) -> float:
    lon1, lat1 = map(radians, start)
    lon2, lat2 = map(radians, finish)
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * asin(sqrt(min(1.0, h)))


@dataclass(frozen=True, slots=True)
class Candidate:
    station: Station
    route_mile: float
    offset_miles: float
    route_point: Point


def route_candidates(coordinates: tuple[Point, ...], total_miles: float, index: StationIndex):
    segments = [(start, finish, distance_miles(start, finish))
                for start, finish in pairwise(coordinates) if start != finish]
    length = sum(segment[2] for segment in segments)
    scale = total_miles / length if length else 0.0
    padding = CORRIDOR_MILES / MILES_PER_DEGREE
    nearest = {}
    miles_before_segment = 0.0

    for (lon1, lat1), (lon2, lat2), miles in segments:
        delta_lon = longitude_delta(lon1, lon2)
        delta_lat = lat2 - lat1
        south, north = min(lat1, lat2) - padding, max(lat1, lat2) + padding
        lon_padding = padding / max(0.01, cos(radians(max(abs(south), abs(north)))))
        west = min(lon1, lon1 + delta_lon) - lon_padding
        east = max(lon1, lon1 + delta_lon) + lon_padding
        lon_scale = cos(radians((lat1 + lat2) / 2))
        segment_x = delta_lon * lon_scale
        squared_length = segment_x ** 2 + delta_lat ** 2
        if not squared_length:
            continue

        for station in index.in_box(west, south, east, north):
            lon, lat = station.location
            x = longitude_delta(lon1, lon) * lon_scale
            y = lat - lat1
            fraction = max(0.0, min(1.0, (x * segment_x + y * delta_lat) / squared_length))
            projected_lat = lat1 + fraction * delta_lat
            projected_lon = (lon1 + fraction * delta_lon + 180) % 360 - 180
            offset = hypot(x - fraction * segment_x, y - fraction * delta_lat) * MILES_PER_DEGREE
            old = nearest.get(station.station_id)
            if offset <= CORRIDOR_MILES and (old is None or offset < old.offset_miles):
                nearest[station.station_id] = Candidate(
                    station, min(total_miles, (miles_before_segment + fraction * miles) * scale),
                    offset, (projected_lon, projected_lat),
                )

        miles_before_segment += miles

    origin = coordinates[0]
    lon, lat = origin
    lon_padding = padding / max(0.01, cos(radians(abs(lat) + padding)))
    start_candidates = []
    for station in index.in_box(lon - lon_padding, lat - padding, lon + lon_padding, lat + padding):
        offset = distance_miles(origin, station.location)
        if offset <= CORRIDOR_MILES:
            start_candidates.append(Candidate(station, 0.0, offset, origin))
    start = min(start_candidates, key=lambda stop: (
        stop.station.price_per_gallon, stop.offset_miles, stop.station.station_id
    ), default=None)
    for candidate in start_candidates:
        nearest.pop(candidate.station.station_id, None)
    return start, sorted(nearest.values(), key=lambda stop: (
        stop.route_mile, stop.station.price_per_gallon, stop.station.station_id
    ))

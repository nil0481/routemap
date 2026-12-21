import json
from contextlib import nullcontext
from dataclasses import dataclass
from math import isfinite
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache

from .stations import Point


METERS_PER_MILE = 1609.344
MAX_RESPONSE_BYTES = 20 * 1024 * 1024
DEMO_HOSTS = {"router.project-osrm.org", "routing.openstreetmap.de"}
demo_lock = Lock()
last_demo_request = float("-inf")


class RoutingError(Exception):
    def __init__(self, code: str, detail: str, status: int):
        super().__init__(detail)
        self.code = code
        self.status = status


@dataclass(frozen=True, slots=True)
class Route:
    coordinates: tuple[Point, ...]
    distance_miles: float
    duration_seconds: float


def get_route(start: Point, finish: Point) -> tuple[Route, str]:
    if start == finish:
        return Route((start, finish), 0.0, 0.0), "bypass"

    endpoints = ";".join(f"{lon:.5f},{lat:.5f}" for lon, lat in (start, finish))
    base_url = settings.OSRM_BASE_URL
    cache_key = f"osrm:driving:{base_url}:{endpoints}"
    existing = cache.get(cache_key)
    if existing is not None:
        return existing, "hit"

    is_demo = urlsplit(base_url).hostname in DEMO_HOSTS
    with demo_lock if is_demo else nullcontext():
        if is_demo:
            existing = cache.get(cache_key)
            if existing is not None:
                return existing, "hit"
            global last_demo_request
            delay = 1.0 - (monotonic() - last_demo_request)
            if delay > 0:
                sleep(delay)
            last_demo_request = monotonic()

        query = urlencode({"overview": "full", "geometries": "geojson", "steps": "false",
                           "generate_hints": "false", "radiuses": "5000;5000"})
        route = fetch_route(f"{base_url}/route/v1/driving/{endpoints}?{query}")
        cache.set(cache_key, route, timeout=settings.ROUTE_CACHE_TTL_SECONDS)
        return route, "miss"


def read_json(response):
    body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("OSRM response exceeded the configured size limit.")
    return json.loads(body)


def fetch_route(url: str) -> Route:
    request = Request(url, headers={"User-Agent": "RouteMap/1.0 (fuel route planner)",
                                    "Accept": "application/json"})
    try:
        try:
            with urlopen(request, timeout=settings.OSRM_TIMEOUT_SECONDS) as response:
                payload = read_json(response)
        except HTTPError as exc:
            with exc:
                if exc.code in {400, 404}:
                    payload = read_json(exc)
                elif exc.code in {429, 503}:
                    raise RoutingError("routing_busy", "The routing provider is temporarily busy.", 503) from exc
                else:
                    raise RoutingError("routing_unavailable", "The routing provider returned an error.", 502) from exc
        if payload.get("code") in {"NoRoute", "NoSegment"}:
            raise RoutingError("route_not_found", "No drivable route was found between these points.", 422)
        if payload.get("code") != "Ok":
            raise ValueError("Unexpected OSRM response code.")
        result = payload["routes"][0]
        geometry = result["geometry"]
        points = tuple((float(lon), float(lat)) for lon, lat in geometry["coordinates"])
        meters = float(result["distance"])
        duration = float(result["duration"])
        if (geometry["type"] != "LineString" or len(points) < 2
                or not all(-180 <= lon <= 180 and -90 <= lat <= 90 for lon, lat in points)
                or not all(isfinite(value) and value >= 0 for value in (meters, duration))
                or (meters > 0 and all(point == points[0] for point in points[1:]))):
            raise ValueError("Invalid OSRM route geometry or metrics.")
        return Route(points, meters / METERS_PER_MILE, duration)
    except TimeoutError as exc:
        raise RoutingError("routing_timeout", "The routing provider timed out.", 504) from exc
    except URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise RoutingError("routing_timeout", "The routing provider timed out.", 504) from exc
        raise RoutingError("routing_unavailable", "The routing provider could not be reached.", 502) from exc
    except OSError as exc:
        raise RoutingError("routing_unavailable", "The routing provider connection failed.", 502) from exc
    except (KeyError, ValueError, OverflowError, IndexError, TypeError, AttributeError) as exc:
        raise RoutingError("invalid_routing_response", "The routing provider returned an invalid route.", 502) from exc

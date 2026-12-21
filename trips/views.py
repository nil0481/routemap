from decimal import Decimal
from functools import lru_cache
from time import perf_counter

from django.apps import apps
from rest_framework.response import Response
from rest_framework.views import APIView

from .geometry import route_candidates
from .optimizer import NoFuelPlan, optimize_fuel
from .routing import RoutingError, get_route
from .serializers import TripRequestSerializer, TripResponseSerializer


ATTRIBUTION = {
    "route": "OSRM",
    "map_data": "© OpenStreetMap contributors",
    "map_data_url": "https://www.openstreetmap.org/copyright",
    "fix_map_url": "https://www.openstreetmap.org/",
    "city_coordinates": "GeoNames (CC BY 4.0)",
}


@lru_cache(maxsize=32)
def plan_route(route, index):
    start, candidates = route_candidates(route.coordinates, route.distance_miles, index)
    return optimize_fuel(route.distance_miles, start, candidates)


class TripView(APIView):
    def post(self, request):
        inputs = TripRequestSerializer(data=request.data)
        inputs.is_valid(raise_exception=True)
        routing_started = perf_counter()
        try:
            route, cache_status = get_route(**inputs.validated_data)
        except RoutingError as exc:
            return Response({"error": {"code": exc.code, "detail": str(exc)}}, status=exc.status)

        planning_started = perf_counter()
        purchases = []
        if route.distance_miles > 0:
            index = apps.get_app_config("trips").station_index
            try:
                purchases = plan_route(route, index)
            except NoFuelPlan as exc:
                return Response({"error": exc.error}, status=422)

        result = TripResponseSerializer({
            "route": {"type": "LineString", "coordinates": route.coordinates},
            "distance_miles": round(route.distance_miles, 3),
            "duration_seconds": round(route.duration_seconds, 1),
            "stops": purchases,
            "total_gallons": sum((purchase.gallons for purchase in purchases), Decimal(0)),
            "total_fuel_cost_usd": sum((purchase.cost_usd for purchase in purchases), Decimal(0)),
            "routing_cache": cache_status,
            "attribution": ATTRIBUTION,
        }).data
        return Response(result, headers={"Server-Timing": (
            f"routing;dur={(planning_started - routing_started) * 1000:.2f}, "
            f"fuel_plan;dur={(perf_counter() - planning_started) * 1000:.2f}"
        )})

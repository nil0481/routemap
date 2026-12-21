from collections import deque
from dataclasses import dataclass
from decimal import Decimal
from itertools import pairwise

from .geometry import Candidate


RANGE_MILES = 500.0
MILES_PER_GALLON = 10.0
EPSILON = 1e-8


class NoFuelPlan(Exception):
    def __init__(self, code: str, detail: str, **context):
        super().__init__(detail)
        self.error = {"code": code, "detail": detail, **context}


@dataclass(frozen=True, slots=True)
class Purchase:
    candidate: Candidate
    gallons: Decimal

    @property
    def cost_usd(self) -> Decimal:
        return self.gallons * self.candidate.station.price_per_gallon


def optimize_fuel(total_miles: float, start: Candidate | None, candidates: list[Candidate]):
    if total_miles <= EPSILON:
        return []
    if start is None:
        raise NoFuelPlan("no_start_station", "No priced station lies within 10 miles of the route origin.")

    stations = [start] + [stop for stop in candidates if (
        0 < stop.route_mile < total_miles and stop.station.station_id != start.station.station_id
    )]
    miles = [stop.route_mile for stop in stations] + [total_miles]
    prices = [stop.station.price_per_gallon for stop in stations]
    for left, right in pairwise(miles):
        if right - left > RANGE_MILES + EPSILON:
            raise NoFuelPlan(
                "fuel_range_exceeded", "A gap between consecutive fueling opportunities exceeds 500 miles.",
                from_route_mile=round(left, 3), to_route_mile=round(right, 3),
                gap_miles=round(right - left, 3),
            )

    # Populate the first strictly cheaper station to the right in one sweep.
    destination = len(prices)
    next_cheaper = [destination] * destination
    stack = []
    for current in reversed(range(destination)):
        while stack and prices[stack[-1]] >= prices[current]:
            stack.pop()
        if stack:
            next_cheaper[current] = stack[-1]
        stack.append(current)

    # Maintain the cheapest reachable station as the window moves forward.
    # At equal prices a later station extends the reach of the following leg.
    cheapest_reachable = []
    window = deque()
    right = 1
    for current in range(destination):
        while window and window[0] <= current:
            window.popleft()
        while right < destination and miles[right] - miles[current] <= RANGE_MILES + EPSILON:
            if right > current:
                while window and prices[window[-1]] >= prices[right]:
                    window.pop()
                window.append(right)
            right += 1
        cheapest_reachable.append(window[0] if window else destination)

    purchases = []
    remaining = 0.0  # Represent all fuel levels in miles until a purchase is made.
    current = 0
    while current < destination:
        cheaper_distance = miles[next_cheaper[current]] - miles[current]
        if cheaper_distance <= RANGE_MILES + EPSILON:
            following, target = next_cheaper[current], min(cheaper_distance, RANGE_MILES)
        else:
            following, target = cheapest_reachable[current], RANGE_MILES
        buy = target - remaining
        if buy > EPSILON:
            purchases.append(Purchase(stations[current], Decimal(str(buy)) / Decimal(str(MILES_PER_GALLON))))
            remaining = target
        remaining -= miles[following] - miles[current]
        current = following
    return purchases

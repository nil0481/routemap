import csv
import logging
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from math import floor


logger = logging.getLogger(__name__)
Point = tuple[float, float]  # longitude, latitude
US_STATES = frozenset("""
AK AL AR AZ CA CO CT DC DE FL GA HI IA ID IL IN KS KY LA MA MD ME MI MN MO MS MT
NC ND NE NH NJ NM NV NY OH OK OR PA RI SC SD TN TX UT VA VT WA WI WV WY
""".split())
GRID_DEGREES = 0.25
WORLD_COLUMNS = int(360 / GRID_DEGREES)


def city_key(city: str, state: str) -> tuple[str, str]:
    ascii_city = unicodedata.normalize("NFKD", city).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", ascii_city.lower()), state.strip().upper()


@dataclass(frozen=True, slots=True)
class Station:
    station_id: str
    name: str
    address: str
    city: str
    state: str
    price_per_gallon: Decimal
    location: Point


class StationIndex:
    def __init__(self, stations):
        self.buckets = defaultdict(list)
        for station in stations:
            lon, lat = station.location
            column = floor(lon / GRID_DEGREES) % WORLD_COLUMNS
            row = floor(lat / GRID_DEGREES)
            self.buckets[column, row].append(station)

    def in_box(self, west: float, south: float, east: float, north: float):
        for column in range(floor(west / GRID_DEGREES), floor(east / GRID_DEGREES) + 1):
            for row in range(floor(south / GRID_DEGREES), floor(north / GRID_DEGREES) + 1):
                yield from self.buckets.get((column % WORLD_COLUMNS, row), ())


def load_stations(prices_path, coordinates_path):
    with coordinates_path.open(encoding="utf-8", newline="") as file:
        cities = {city_key(row["city"], row["state"]): (float(row["lon"]), float(row["lat"]))
                  for row in csv.DictReader(file)}

    by_id = {}
    unmatched = set()
    with prices_path.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            city, state = row["City"].strip(), row["State"].strip().upper()
            if state not in US_STATES:
                continue
            key = city_key(city, state)
            if key not in cities:
                unmatched.add(key)
                continue
            price = Decimal(row["Retail Price"])
            if not price.is_finite() or price <= 0:
                continue
            station_id = row["OPIS Truckstop ID"].strip()
            if station_id not in by_id or price < by_id[station_id].price_per_gallon:
                by_id[station_id] = Station(
                    station_id, row["Truckstop Name"].strip(), row["Address"].strip(),
                    city, state, price, cities[key],
                )

    if not by_id:
        raise ValueError("No US fuel stations could be matched to the city coordinate data.")

    
    cheapest_by_location = {}
    for station in by_id.values():
        previous = cheapest_by_location.get(station.location)
        if previous is None or (station.price_per_gallon, station.station_id) < (
            previous.price_per_gallon, previous.station_id
        ):
            cheapest_by_location[station.location] = station
    logger.info("Loaded %d US station IDs at %d city points (%d unmatched city keys)",
                len(by_id), len(cheapest_by_location), len(unmatched))
    return StationIndex(cheapest_by_location.values())

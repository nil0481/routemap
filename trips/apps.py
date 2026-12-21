from django.apps import AppConfig
from django.conf import settings

from .stations import load_stations


class TripsConfig(AppConfig):
    name = "trips"

    def ready(self):
        self.station_index = load_stations(settings.FUEL_PRICES_PATH, settings.CITY_COORDINATES_PATH)

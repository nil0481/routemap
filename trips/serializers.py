from math import isfinite
from decimal import ROUND_HALF_UP

from rest_framework import serializers

from .boundaries import in_usa


class CoordinateField(serializers.FloatField):
    def to_internal_value(self, data):
        if isinstance(data, bool):
            self.fail("invalid")
        value = super().to_internal_value(data)
        if not isfinite(value):
            self.fail("invalid")
        return value


class LocationSerializer(serializers.Serializer):
    lat = CoordinateField(min_value=-90, max_value=90)
    lon = CoordinateField(min_value=-180, max_value=180)

    def validate(self, attrs):
        point = attrs["lon"], attrs["lat"]
        if not in_usa(point):
            raise serializers.ValidationError("Provide a location within the 50 US states or Washington, DC.")
        return tuple(round(coordinate, 5) for coordinate in point)


class TripRequestSerializer(serializers.Serializer):
    start = LocationSerializer()
    finish = LocationSerializer()


class FuelStopSerializer(serializers.Serializer):
    station_id = serializers.CharField(source="candidate.station.station_id")
    name = serializers.CharField(source="candidate.station.name")
    address = serializers.CharField(source="candidate.station.address")
    city = serializers.CharField(source="candidate.station.city")
    state = serializers.CharField(source="candidate.station.state")
    estimated_location = serializers.ListField(source="candidate.station.location", child=serializers.FloatField())
    route_point = serializers.ListField(source="candidate.route_point", child=serializers.FloatField())
    route_mile = serializers.SerializerMethodField()
    straight_line_offset_miles = serializers.SerializerMethodField()
    price_per_gallon_usd = serializers.DecimalField(source="candidate.station.price_per_gallon",
                                                    max_digits=14, decimal_places=8)
    gallons_bought = serializers.DecimalField(source="gallons", max_digits=12, decimal_places=6,
                                              rounding=ROUND_HALF_UP)
    cost_usd = serializers.DecimalField(max_digits=14, decimal_places=2, rounding=ROUND_HALF_UP)

    def get_route_mile(self, purchase):
        return round(purchase.candidate.route_mile, 3)

    def get_straight_line_offset_miles(self, purchase):
        return round(purchase.candidate.offset_miles, 3)


class TripResponseSerializer(serializers.Serializer):
    route = serializers.DictField()
    distance_miles = serializers.FloatField()
    duration_seconds = serializers.FloatField()
    stops = FuelStopSerializer(many=True)
    total_gallons = serializers.DecimalField(max_digits=14, decimal_places=6, rounding=ROUND_HALF_UP)
    total_fuel_cost_usd = serializers.DecimalField(max_digits=16, decimal_places=2, rounding=ROUND_HALF_UP)
    routing_cache = serializers.ChoiceField(choices=["hit", "miss", "bypass"])
    attribution = serializers.DictField()

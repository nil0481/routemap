from django.urls import path

from trips.views import TripView


urlpatterns = [path("api/v1/trips/", TripView.as_view(), name="trip-plan")]

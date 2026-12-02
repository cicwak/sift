from django.urls import include, path

urlpatterns = [
    path("library/", include("catalog.urls")),
    path("library/loans/", include("loans.urls")),
    path("library/reservations/", include("reservations.urls")),
    path("library/branches/", include("branches.urls")),
    path("library/events/", include("events.urls")),
]

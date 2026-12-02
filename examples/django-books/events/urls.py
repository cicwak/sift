from django.urls import path

from . import views

urlpatterns = [
    path("reading-club/", views.reading_club, name="reading-club"),
]

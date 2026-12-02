from django.urls import path

from . import views

urlpatterns = [
    path("", views.branch_list, name="branch-list"),
    path("<slug:branch>/hours/", views.opening_hours, name="opening-hours"),
]

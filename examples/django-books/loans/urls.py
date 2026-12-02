from django.urls import path

from . import views

urlpatterns = [
    path("books/<int:book_id>/terms/", views.loan_terms, name="loan-terms"),
]

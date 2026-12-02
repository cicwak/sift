from django.urls import path

from .views import BookView

urlpatterns = [
    path("books/<int:book_id>/", BookView.as_view(), name="book-detail"),
]

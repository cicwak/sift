from django.http import JsonResponse
from django.views import View

from .books import find_book


class BookView(View):
    def get(self, request, book_id):
        book = find_book(book_id)
        if book is None:
            return JsonResponse({"error": "Книга не найдена"}, status=404)
        return JsonResponse(book)

    def post(self, request, book_id):
        return JsonResponse({"error": "Каталог доступен только для чтения"}, status=405)

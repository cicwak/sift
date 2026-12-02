from django.http import JsonResponse

from catalog.books import find_book

WAITING_LIST = {1: 3}


def reservation_queue(request, book_id):
    book = find_book(book_id)
    if book is None:
        return JsonResponse({"error": "Книга не найдена"}, status=404)
    return JsonResponse({"title": book["title"], "waiting": WAITING_LIST.get(book_id, 0)})

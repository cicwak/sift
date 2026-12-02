from django.http import JsonResponse

from catalog.books import find_book

LOAN_PERIOD_DAYS = 21


def loan_terms(request, book_id):
    book = find_book(book_id)
    if book is None:
        return JsonResponse({"error": "Книга не найдена"}, status=404)
    return JsonResponse({"title": book["title"], "period_days": LOAN_PERIOD_DAYS})

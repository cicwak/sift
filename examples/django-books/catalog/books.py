BOOKS = {
    1: {"title": "Солярис", "author": "Станислав Лем"},
    2: {"title": "Земноморье", "author": "Урсула Ле Гуин"},
}


def find_book(book_id: int) -> dict | None:
    return BOOKS.get(book_id)

# Примеры sift

Запускайте команды из корня репозитория sift. Каждая откроет локальный предпросмотр одного проекта. Django и FastAPI для просмотра исходников устанавливать не требуется. Чтобы завершить просмотр и освободить терминал для следующей команды, нажмите Ctrl+C.

### Сравнить независимые и общие функции

В FastAPI пять роутеров и семь операций GET: просмотр заказа, список складов, расчёт доставки, пункты самовывоза, итог покупки, просмотр счёта и часы поддержки. В Django пять URLconf и шесть адресов: карточка книги, условия выдачи, очередь бронирования, список филиалов, часы филиала и читательский клуб.

Запускайте команды по очереди. В панели **«Откуда вызывается»** нажимайте на имена обработчиков, чтобы дойти до маршрутов. Слева видно, какие файлы нужны для каждого случая.

| Команда | Какие маршруты видны | Файлов в дереве |
|---|---|---:|
| `sift --root examples/fastapi-orders support/routes.py::support_hours` | Только часы поддержки | 2 |
| `sift --root examples/fastapi-orders shipping/rates.py::delivery_fee` | Расчёт доставки и итог покупки | 4 |
| `sift --root examples/django-books events/views.py::reading_club` | Только читательский клуб | 3 |
| `sift --root examples/django-books catalog/books.py::find_book` | Карточка книги, условия выдачи и очередь бронирования | 8 |

Для проверки сворачивания откройте срез `delivery_fee`, затем файл `shipping/routes.py`. Обработчик `shipping_quote` виден сразу. Нижнее `…` раскрывает соседний `pickup_points`: он зарегистрирован в том же роутере, но стоимость доставки ему не нужна.

### Django · от функции до URL

```sh
sift --root examples/django-books catalog/books.py::find_book
```

Выберите «Откуда вызывается» и нажмите на `BookView.get`. По входящим связям можно подняться через `dispatch` и `as_view()` до маршрута `/library/books/<int:book_id>/`. В файле представления нажмите на нижнее `…`, чтобы открыть соседний метод `post`.

### FastAPI · от обработчика до зависимостей

```sh
sift --root examples/fastapi-orders orders/routes.py::get_order
```

В «Что использует» откройте `order_service`, затем `default_warehouse`. Это цепочка из двух `Depends`. Вернитесь к обработчику и откройте `OrderService.describe`, чтобы увидеть, где заказ получает статус `OrderStatus.SHIPPED`. Во вкладке «Откуда вызывается» у обработчика виден полный маршрут `GET /api/orders/{order_id}`.

### Python · расчёт стоимости доставки

```sh
sift --root examples/python-shipping rates.py::shipping_fee
```

Откройте `FREE_FROM`, чтобы увидеть порог бесплатной доставки. В разделе «Откуда вызывается» у функции виден `checkout`. В файле `rates.py` нижнее `…` раскрывает функцию форматирования чека. Сам пример можно выполнить командой `python3 examples/python-shipping/checkout.py` — получится «К оплате 2150 ₽».

### Другие способы выбрать код

```sh
# Выбрать символ из списка в браузере
sift --root examples/fastapi-orders orders/service.py

# Выбрать переменную fee по позиции в исходнике
sift --root examples/python-shipping checkout.py:5:5

# Получить тот же срез Django в JSON
sift --root examples/django-books --format json catalog/books.py::find_book
```

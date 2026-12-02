Первый выпуск sift. Выберите символ Python и откройте локальный браузер кода с путями к вызывающим функциям, маршрутам FastAPI и Django. Срез сохраняет дерево проекта, исходные номера строк и переходы к определениям.

### Установка

На macOS и Linux скачайте и запустите `install.sh`. В Windows PowerShell используйте `install.ps1`. Каждый установщик выбирает архитектуру и проверяет SHA-256. Бинарники для ручной установки перечислены ниже в Assets.

[Команды установки и руководство](https://github.com/cicwak/sift/blob/v0.1.0/README.md) · [Примеры FastAPI, Django и Python](https://github.com/cicwak/sift/tree/v0.1.0/examples)

```sh
sift --version
sift --root examples/fastapi-orders orders/routes.py::get_order
```

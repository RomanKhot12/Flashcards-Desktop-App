# Эти ошибки ловим в окнах и показываем текст, а не traceback.


class FlashcardsError(Exception):
    pass


# пустое поле или слишком длинный текст
class ValidationError(FlashcardsError):
    pass


# колода с таким названием уже есть
class DuplicateError(FlashcardsError):
    pass


class NotFoundError(FlashcardsError):
    pass


class ImageError(FlashcardsError):
    pass

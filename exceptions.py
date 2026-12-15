"""Ошибки бота."""


class PracticumError(Exception):
    """Не удалось получить данные Практикума."""


class UnknownStatusError(Exception):
    """Практикум вернул неизвестный статус."""

"""Уведомления о проверке домашних работ."""

import logging
import os
import sys
import time
from http import HTTPStatus

import requests
import vk_api
from dotenv import load_dotenv
from vk_api.exceptions import VkApiError
from vk_api.vk_api import VkApiMethod
from vk_api.utils import get_random_id

from exceptions import PracticumError, UnknownStatusError

load_dotenv()

PRACTICUM_TOKEN: str | None = os.getenv('PRACTICUM_TOKEN')
VK_TOKEN: str | None = os.getenv('VK_TOKEN')
VK_USER_ID: str | None = os.getenv('VK_USER_ID')
REQUEST_TIMEOUT: int = 15
RETRY_PERIOD: int = 600
ENDPOINT: str = 'https://practicum.yandex.ru/api/user_api/homework_statuses/'
HEADERS: dict[str, str] = {'Authorization': f'OAuth {PRACTICUM_TOKEN}'}


HOMEWORK_VERDICTS: dict[str, str] = {
    'approved': 'Работа проверена: ревьюеру всё понравилось. Ура!',
    'reviewing': 'Работа взята на проверку ревьюером.',
    'rejected': 'Работа проверена: у ревьюера есть замечания.'
}


def check_tokens() -> bool:
    """Проверяет наличие обязательных настроек."""
    settings = {
        'PRACTICUM_TOKEN': PRACTICUM_TOKEN,
        'VK_TOKEN': VK_TOKEN,
        'VK_USER_ID': VK_USER_ID,
    }
    missing = [
        key for key, value in settings.items() if not (value or '').strip()
    ]
    if missing:
        logging.critical('Не заданы переменные: %s', ', '.join(missing))
    return not missing


def send_message(vk: VkApiMethod, message: str) -> bool:
    """Возвращает признак успешной отправки сообщения в VK."""
    try:
        vk.messages.send(
            user_id=VK_USER_ID, message=message, random_id=get_random_id()
        )
    except (VkApiError, requests.RequestException) as error:
        logging.error('Ошибка отправки в VK: %s', type(error).__name__)
        return False
    logging.debug('Бот отправил сообщение "%s"', message)
    return True


def get_api_answer(timestamp: int) -> dict:
    """Запрашивает обновления с указанной временной метки Unix."""
    try:
        response = requests.get(
            ENDPOINT, headers=HEADERS, params={'from_date': timestamp},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as error:
        raise PracticumError(
            f'Ошибка запроса к {ENDPOINT}: {type(error).__name__}'
        ) from error
    if response.status_code != HTTPStatus.OK:
        raise PracticumError(
            f'{ENDPOINT} недоступен. Код ответа: {response.status_code}'
        )
    try:
        return response.json()
    except ValueError as error:
        raise PracticumError('Практикум вернул некорректный JSON.') from error


def check_response(response: dict) -> list[dict]:
    """Проверяет структуру ответа и возвращает список работ."""
    if not isinstance(response, dict):
        raise TypeError('Ответ Практикума должен быть словарём.')
    for key in ('homeworks', 'current_date'):
        if key not in response:
            raise KeyError(f'В ответе отсутствует ключ {key}.')
    if not isinstance(response['homeworks'], list):
        raise TypeError('homeworks должен быть списком.')
    if type(response['current_date']) is not int:
        raise TypeError('current_date должен быть целым числом.')
    return response['homeworks']


def parse_status(homework: dict) -> str:
    """Формирует уведомление о статусе одной работы."""
    if not isinstance(homework, dict):
        raise TypeError('Описание работы должно быть словарём.')
    for key in ('homework_name', 'status'):
        if key not in homework:
            raise KeyError(f'В описании работы отсутствует ключ {key}.')
    homework_name = homework['homework_name']
    status = homework['status']
    if status not in HOMEWORK_VERDICTS:
        raise UnknownStatusError(f'Неизвестный статус работы: {status}')
    verdict = HOMEWORK_VERDICTS[status]
    return f'Изменился статус проверки работы "{homework_name}". {verdict}'


def main() -> None:
    """Проверяет последнюю работу и уведомляет о смене статуса."""
    if not check_tokens():
        sys.exit(1)
    vk_session = vk_api.VkApi(token=VK_TOKEN)
    vk = vk_session.get_api()
    timestamp = int(time.time())
    last_message = None

    while True:
        try:
            response = get_api_answer(timestamp)
            homeworks = check_response(response)
            if not homeworks:
                logging.debug('Новых статусов нет.')
                continue

            message = parse_status(homeworks[0])
            if message == last_message:
                logging.debug('Статус работы не изменился.')
                continue
            if not send_message(vk, message):
                continue
        except (
            PracticumError, UnknownStatusError, KeyError, TypeError
        ) as error:
            message = f'Сбой в работе программы: {error}'
            logging.error(message)
            if message != last_message and send_message(vk, message):
                last_message = message
        except Exception as error:
            logging.error('Непредвиденный сбой: %s', type(error).__name__)
        else:
            timestamp = response.get('current_date', timestamp)
            last_message = message
        finally:
            time.sleep(RETRY_PERIOD)


if __name__ == '__main__':
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s [%(levelname)s] %(message)s',
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    main()

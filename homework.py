"""Уведомления о проверке домашних работ."""

import logging
import os
import sys
import time
from http import HTTPStatus

import requests
import vk_api
from dotenv import load_dotenv
from vk_api.utils import get_random_id

from exceptions import PracticumError, UnknownStatusError

load_dotenv()

PRACTICUM_TOKEN = os.getenv('PRACTICUM_TOKEN')
VK_TOKEN = os.getenv('VK_TOKEN')
VK_USER_ID = os.getenv('VK_USER_ID')
REQUEST_TIMEOUT = 15
RETRY_PERIOD = 600
ENDPOINT = 'https://practicum.yandex.ru/api/user_api/homework_statuses/'
HEADERS = {'Authorization': f'OAuth {PRACTICUM_TOKEN}'}


HOMEWORK_VERDICTS = {
    'approved': 'Работа проверена: ревьюеру всё понравилось. Ура!',
    'reviewing': 'Работа взята на проверку ревьюером.',
    'rejected': 'Работа проверена: у ревьюера есть замечания.'
}


def check_tokens():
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


def send_message(vk, message):
    """Возвращает признак успешной отправки сообщения в VK."""
    try:
        vk.messages.send(
            user_id=VK_USER_ID, message=message, random_id=get_random_id()
        )
    except Exception as error:
        logging.error('Ошибка отправки в VK: %s', type(error).__name__)
        return False
    logging.debug('Бот отправил сообщение "%s"', message)
    return True


def get_api_answer(timestamp):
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


def check_response(response):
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


def parse_status(homework):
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


def main():
    """Проверяет статусы и повторяет недоставленные уведомления."""
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s [%(levelname)s] %(message)s',
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    if not check_tokens():
        sys.exit(1)
    vk_session = vk_api.VkApi(token=VK_TOKEN)
    vk = vk_session.get_api()
    timestamp = int(time.time())
    last_error = None
    delivered = {}
    while True:
        try:
            response = get_api_answer(timestamp)
            homeworks = check_response(response)
            if not homeworks:
                logging.debug('Новых статусов нет.')
            for homework in homeworks:
                message = parse_status(homework)
                key = homework.get('id', homework['homework_name'])
                if delivered.get(key) == message:
                    continue
                if not send_message(vk, message):
                    break
                delivered[key] = message
            else:
                timestamp = response['current_date']
                last_error = None
        except Exception as error:
            message = f'Сбой в работе программы: {error}'
            logging.error(message)
            if message != last_error and send_message(vk, message):
                last_error = message
        time.sleep(RETRY_PERIOD)


if __name__ == '__main__':
    main()

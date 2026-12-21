"""Strict input validation for administrative metadata.

The API never accepts connection URLs, filesystem paths or commands that could be
executed later. Values checked here are descriptive references only.
"""
import ipaddress
import re
import unicodedata
from datetime import datetime

CONTROL = re.compile(r'[\x00-\x1f\x7f]')
HOST_LABEL = re.compile(r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$')
CREDENTIALS_REF = re.compile(r'^secret-ref://[a-z0-9][a-z0-9_-]{0,63}/[a-z0-9][a-z0-9._/-]{0,127}$')
KEY_ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$')
DATABASE_REF = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$')
SHA256 = re.compile(r'^[a-f0-9]{64}$')
WINDOW_TIME = re.compile(r'^([01][0-9]|2[0-3]):([0-5][0-9])$')


def _text(value, field, maximum=160):
    if not isinstance(value, str):
        raise ValueError(f'{field} must be a string')  # noqa: TRY004
    value = unicodedata.normalize('NFC', value).strip()
    if not value or len(value) > maximum or CONTROL.search(value):
        raise ValueError(f'{field} is invalid')
    if '<' in value or '>' in value:
        raise ValueError(f'{field} contains unsafe characters')
    return value


def safe_name(value, field='name', maximum=160):
    return _text(value, field, maximum)


def safe_search(value):
    if value is None:
        return None
    value = _text(value, 'search', 120)
    if '%' in value or '_' in value:
        return value
    return value


def hostname(value, field='host'):
    value = _text(value, field, 253).lower().rstrip('.')
    if '://' in value or '/' in value or '@' in value or ':' in value or '?' in value or '#' in value:
        raise ValueError(f'{field} must be a hostname, not a URL')
    try:
        ipaddress.ip_address(value)
        return value
    except ValueError:
        pass
    labels = value.split('.')
    if any(not HOST_LABEL.fullmatch(label) for label in labels):
        raise ValueError(f'{field} is not a valid hostname')
    return value


def domain(value):
    return hostname(value, 'domain')


def credentials_reference(value):
    value = _text(value, 'credentials_reference', 200)
    if not CREDENTIALS_REF.fullmatch(value) or '..' in value:
        raise ValueError('credentials_reference must be a secret-ref:// reference')
    return value


def relative_reference(value, field='reference', maximum=255):
    value = _text(value, field, maximum)
    if value.startswith('/') or '\\' in value or '://' in value or '?' in value or '#' in value:
        raise ValueError(f'{field} must be a relative reference')
    parts = value.split('/')
    if any(part in {'', '.', '..'} for part in parts):
        raise ValueError(f'{field} contains an unsafe path segment')
    return value


def authorized_restore_destination(value):
    value = relative_reference(value, 'authorized_destination', 255)
    if not value.startswith('restore/'):
        raise ValueError('authorized_destination must stay under restore/')
    return value


def directory_reference(value):
    value = relative_reference(value, 'authorized_directory', 200)
    return value.rstrip('/')


def database_reference(value):
    value = _text(value, 'database_reference', 64)
    if not DATABASE_REF.fullmatch(value):
        raise ValueError('database_reference is invalid')
    return value


def key_identifier(value):
    value = _text(value, 'public_key_id', 128)
    if not KEY_ID.fullmatch(value):
        raise ValueError('public_key_id is invalid')
    return value


def sha256(value):
    value = _text(value, 'sha256', 64).lower()
    if not SHA256.fullmatch(value):
        raise ValueError('sha256 must be 64 lowercase hex characters')
    return value


def allowed_window(value):
    if not isinstance(value, dict) or set(value) - {'start', 'end', 'timezone'}:
        raise ValueError('allowed_window must contain start, end and timezone')
    if set(value) != {'start', 'end', 'timezone'}:
        raise ValueError('allowed_window must contain start, end and timezone')
    if value.get('timezone') != 'UTC':
        raise ValueError('allowed_window timezone must be UTC')
    start, end = value.get('start'), value.get('end')
    for label, item in (('start', start), ('end', end)):
        if not isinstance(item, str) or not WINDOW_TIME.fullmatch(item):
            raise ValueError(f'allowed_window {label} must be HH:MM')
    start_time = datetime.strptime(start, '%H:%M').time()
    end_time = datetime.strptime(end, '%H:%M').time()
    if start_time >= end_time:
        raise ValueError('allowed_window start must be before end')
    return {'start': start, 'end': end, 'timezone': 'UTC'}


def string_list(value, field, validator, maximum=20):
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError(f'{field} must be a list with at most {maximum} entries')
    return [validator(item) for item in value]

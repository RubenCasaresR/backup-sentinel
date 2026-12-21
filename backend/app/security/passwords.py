"""Argon2id password hashing with explicit production-safe defaults.

Parameters intentionally use Argon2id at a development-friendly but non-trivial
cost. Tests must not reduce these values; test-only databases only make the
suite slower, never weaker.
"""
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 1024
HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16)


class PasswordPolicyError(ValueError):
    pass


def validate_password(password):
    if not isinstance(password, str):
        raise PasswordPolicyError('password must be a string')
    if len(password) < MIN_PASSWORD_LENGTH:
        raise PasswordPolicyError(f'password must contain at least {MIN_PASSWORD_LENGTH} characters')
    if len(password) > MAX_PASSWORD_LENGTH:
        raise PasswordPolicyError(f'password must contain at most {MAX_PASSWORD_LENGTH} characters')
    if password.strip() != password:
        raise PasswordPolicyError('password must not start or end with whitespace')
    lowered = password.lower()
    common = ('password', 'contrasena', 'contraseña', 'backup-sentinel', 'admin123', 'qwerty', '123456')
    if any(token in lowered for token in common):
        raise PasswordPolicyError('password is too common for this environment')
    if len(set(password)) < 6:
        raise PasswordPolicyError('password does not contain enough distinct characters')
    return password


def hash_password(password):
    validate_password(password)
    return HASHER.hash(password)


def verify_password(password_hash, password):
    if not isinstance(password, str) or len(password) > MAX_PASSWORD_LENGTH:
        return False
    try:
        return HASHER.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def needs_rehash(password_hash):
    try:
        return HASHER.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True

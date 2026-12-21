"""Bounded, canonical protocol data and standard authentication primitives."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import uuid

FORMAT = 'backup-sentinel-transfer/1'
MAX_CHUNK = 8 * 1024 * 1024
MAX_METADATA = 16384
FIELDS = {'format', 'object_id', 'agent_id', 'system_id', 'encryption_key_id', 'signing_key_id', 'payload_size', 'payload_sha256', 'chunk_size'}


def require(condition, message='validation rejected'):
    if not condition:
        raise ValueError(message)


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode() + b'\n'


def decode(data):
    require(len(data) <= MAX_METADATA)
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result)
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=unique)


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', value) is not None)
    return value


def object_id(value):
    require(isinstance(value, str) and str(uuid.UUID(value)) == value)
    return value


def hex_digest(value):
    require(isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value) is not None)
    return value


def descriptor(data):
    require(isinstance(data, dict) and set(data) == FIELDS and data['format'] == FORMAT)
    object_id(data['object_id'])
    for key in ('agent_id', 'system_id', 'encryption_key_id', 'signing_key_id'):
        identifier(data[key])
    require(type(data['payload_size']) is int and 0 < data['payload_size'] <= 8 * 1024**3)
    require(type(data['chunk_size']) is int and 1024 <= data['chunk_size'] <= MAX_CHUNK)
    require((data['payload_size'] + data['chunk_size'] - 1) // data['chunk_size'] <= 100000)
    hex_digest(data['payload_sha256'])
    return data


def private_file(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink())
    require(path.stat().st_uid == os.getuid() and stat.S_IMODE(path.stat().st_mode) == 0o600)
    return path


def private_root(path):
    path = Path(path)
    require(path.is_absolute() and path == path.resolve() and not path.is_symlink())
    require(path.is_dir() and path.stat().st_uid == os.getuid() and stat.S_IMODE(path.stat().st_mode) == 0o700)
    return path


def file_hash(path):
    require(Path(path).is_file() and not Path(path).is_symlink())
    with open(path, 'rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def mac(secret, agent, credential, method, path, timestamp, nonce, digest):
    # Standard HMAC-SHA256; protocol canonicalization is specified in transfer-protocol.md.
    message = '\n'.join((FORMAT, agent, credential, method, path, str(timestamp), nonce, digest)).encode()
    return hmac.new(secret, message, hashlib.sha256).hexdigest()

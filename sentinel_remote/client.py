"""Stdlib coordinator; HTTPS requests are always made by cURL with validated TLS."""
import base64
import fcntl
import hashlib
import os
from pathlib import Path
import re
import subprocess
import time
import uuid
from urllib.parse import urlsplit

from sentinel_core.durable import atomic_bytes
from sentinel_remote.common import MAX_CHUNK, canonical, decode, file_hash, identifier, mac, private_file, private_root, require
from sentinel_remote.crypto import authenticate


class TransferError(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code
        super().__init__(f'transport status={status} code={code}')


def config(path):
    data = decode(private_file(path).read_bytes())
    keys = {'profile', 'agent_id', 'systems', 'endpoint', 'ca_file', 'credential_id', 'auth_secret', 'spool_root', 'recipient', 'encryption_key_id', 'signing_key_id', 'signing_key', 'signing_public_key', 'chunk_size', 'max_spool_bytes', 'connect_timeout', 'operation_timeout', 'crypto_timeout', 'attempts'}
    require(set(data) == keys and data['profile'] == 'shared-hosting-v1', 'incompatible runtime profile')
    identifier(data['agent_id'])
    require(isinstance(data['systems'], list) and bool(data['systems']))
    for system in data['systems']:
        identifier(system)
    for key in ('credential_id', 'signing_key_id', 'encryption_key_id'):
        identifier(data[key])
    endpoint = urlsplit(data['endpoint'])
    require(endpoint.scheme == 'https' and endpoint.hostname and not endpoint.username and not endpoint.password and not endpoint.query and not endpoint.fragment and endpoint.path in ('', '/'), 'HTTPS endpoint required')
    require(re.fullmatch(r'age1[0-9a-z]{58}', data['recipient']) is not None, 'age X25519 recipient required')
    for key, minimum, maximum in (('chunk_size', 1024, MAX_CHUNK), ('max_spool_bytes', 1024*1024, 32*1024**3), ('connect_timeout', 1, 30), ('operation_timeout', 1, 600), ('crypto_timeout', 1, 3600), ('attempts', 1, 5)):
        require(type(data[key]) is int and minimum <= data[key] <= maximum)
    for key in ('ca_file', 'auth_secret', 'signing_key', 'signing_public_key'):
        private_file(data[key])
    secret = private_file(data['auth_secret']).read_text().strip()
    require(re.fullmatch('[0-9a-f]{64}', secret) is not None)
    private_root(data['spool_root'])
    return data


class CurlClient:
    def __init__(self, settings):
        self.settings = settings

    def request(self, method, path, data=b'', body_file=None, headers_override=None):
        require(method in ('GET', 'POST', 'PUT', 'DELETE'))
        require(re.fullmatch(r'/v1/transfers(?:/[a-f0-9-]{36}(?:/finalize|/blocks/[0-9]{1,6})?)?', path) is not None)
        digest = file_hash(body_file) if body_file else hashlib.sha256(data).hexdigest()
        length = Path(body_file).stat().st_size if body_file else len(data)
        require(length <= MAX_CHUNK)
        work = private_root(self.settings['spool_root'])
        temp = None
        if length and body_file is None:
            temp = work / ('.request-' + str(uuid.uuid4()))
            atomic_bytes(temp, data)
            body_file = temp
        try:
            for attempt in range(self.settings['attempts']):
                now, nonce = int(time.time()), uuid.uuid4().hex
                secret = bytes.fromhex(private_file(self.settings['auth_secret']).read_text().strip())
                headers = {
                    'X-Sentinel-Agent': self.settings['agent_id'],
                    'X-Sentinel-Credential': self.settings['credential_id'],
                    'X-Sentinel-Time': str(now), 'X-Sentinel-Nonce': nonce,
                    'X-Sentinel-SHA256': digest,
                    'X-Sentinel-MAC': mac(secret, self.settings['agent_id'], self.settings['credential_id'], method, path, now, nonce, digest),
                    'Content-Length': str(length), 'Content-Type': 'application/octet-stream' if method == 'PUT' else 'application/json',
                }
                if headers_override:
                    headers.update(headers_override)
                def quoted(value):
                    require('\n' not in value and '\r' not in value)
                    return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'
                options = [('url', self.settings['endpoint'].rstrip('/') + path), ('request', method), ('cacert', self.settings['ca_file']),
                           ('connect-timeout', str(self.settings['connect_timeout'])), ('max-time', str(self.settings['operation_timeout'])),
                           ('max-filesize', '16384'), ('proto', '=https'), ('tlsv1.2', None), ('silent', None), ('show-error', None),
                           ('write-out', '\\n%{http_code}'), ('noproxy', '*')]
                options += [('header', key + ': ' + value) for key, value in headers.items()]
                if body_file:
                    options.append(('data-binary', '@' + str(body_file)))
                configuration = '\n'.join(key if value is None else key + ' = ' + quoted(value) for key, value in options) + '\n'
                result = subprocess.run(['curl', '--disable', '--config', '-'], check=False, input=configuration.encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=self.settings['operation_timeout'] + 5)
                if result.returncode:
                    if result.returncode in (60, 77):
                        raise TransferError(0, 'tls_validation_failed')
                    status, response = 0, {'error': 'network_failure'}
                else:
                    raw, raw_status = result.stdout.rsplit(b'\n', 1)
                    status, response = int(raw_status), decode(raw)
                if 200 <= status < 300:
                    return response
                if status not in (0, 408, 429, 500, 502, 503, 504) or attempt + 1 == self.settings['attempts']:
                    raise TransferError(status, response.get('error', 'request_failed'))
                time.sleep(min(2**attempt, 4))
        finally:
            if temp:
                temp.unlink(missing_ok=True)


def send(sealed, settings):
    sealed = Path(sealed)
    desc = authenticate(sealed, settings['signing_public_key'])
    require(desc['agent_id'] == settings['agent_id'] and desc['system_id'] in settings['systems'])
    require(sealed.parent == private_root(settings['spool_root']))
    lock = os.open(sealed / 'transfer.lock', os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    block = None
    locked = False
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        locked = True
        client = CurlClient(settings)
        request = canonical({'descriptor': desc, 'signature': base64.b64encode((sealed / 'transfer.sig').read_bytes()).decode()})
        progress = client.request('POST', '/v1/transfers', request)
        sid = progress['session_id']
        from sentinel_remote.common import object_id
        object_id(sid)
        path = '/v1/transfers/' + sid
        progress = client.request('GET', path)
        require(progress['descriptor'] == desc)
        atomic_bytes(sealed / 'state.json', canonical({'state': 'transferring', 'session_id': sid, 'offset': progress['offset']}))
        with (sealed / 'payload.age').open('rb') as source:
            offset = progress['offset']
            require(type(offset) is int and 0 <= offset <= desc['payload_size'])
            while offset < desc['payload_size']:
                require(offset % desc['chunk_size'] == 0)
                source.seek(offset)
                block = sealed / ('.block-' + str(uuid.uuid4()))
                atomic_bytes(block, source.read(min(desc['chunk_size'], desc['payload_size'] - offset)))
                progress = client.request('PUT', path + '/blocks/' + str(offset // desc['chunk_size']), body_file=block)
                expected = offset + block.stat().st_size
                require(progress['offset'] == expected, 'unexpected receiver progress')
                offset = expected
                block.unlink()
                block = None
                atomic_bytes(sealed / 'state.json', canonical({'state': 'transferring', 'session_id': sid, 'offset': offset}))
        progress = client.request('POST', path + '/finalize')
        confirmation = client.request('GET', path)
        require(progress['state'] == confirmation['state'] == 'remote_verified' and confirmation['descriptor'] == desc and confirmation['offset'] == desc['payload_size'])
        atomic_bytes(sealed / 'state.json', canonical(confirmation))
        return confirmation
    except BaseException:
        # Restart always queries the server; local progress is only informational.
        state = {'state': 'incomplete', 'object_id': desc['object_id']}
        if 'sid' in locals():
            state['session_id'] = sid
        if locked:
            atomic_bytes(sealed / 'state.json', canonical(state))
        raise
    finally:
        if block:
            block.unlink(missing_ok=True)
        os.close(lock)

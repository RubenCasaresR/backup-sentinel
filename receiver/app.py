"""Bounded HTTPS-only FastAPI transfer surface; no administrative endpoints."""
import asyncio
import base64
import hashlib
import hmac
import os
import re
import sqlite3
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.requests import ClientDisconnect

from receiver.storage import LocalStore, Rejected, reject
from sentinel_remote.common import MAX_CHUNK, MAX_METADATA, decode, hex_digest, identifier, mac, object_id


def create_app(root=None, registry=None):
    os.umask(0o077)
    store = LocalStore(root or os.environ['SENTINEL_STORAGE'], registry or os.environ['SENTINEL_REGISTRY'])
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    semaphore = asyncio.Semaphore(8)

    @app.middleware('http')
    async def security(request, call_next):
        acquired = False
        try:
            reject(request.url.scheme == 'https', 400, 'https_required')
            reject(not request.url.query, 400, 'query_not_allowed')
            reject(not semaphore.locked(), 429, 'concurrency_limit')
            await semaphore.acquire()
            acquired = True
            headers = request.headers
            # Duplicate signed headers are ambiguous and are rejected.
            for key in ('x-sentinel-agent', 'x-sentinel-credential', 'x-sentinel-time', 'x-sentinel-nonce', 'x-sentinel-sha256', 'x-sentinel-mac', 'content-length'):
                reject(len(headers.getlist(key)) == 1, 401, 'authentication_required')
            agent, credential = identifier(headers['x-sentinel-agent']), identifier(headers['x-sentinel-credential'])
            now, timestamp = int(time.time()), int(headers['x-sentinel-time'])
            nonce, digest = headers['x-sentinel-nonce'], hex_digest(headers['x-sentinel-sha256'])
            reject(abs(now-timestamp) <= 120 and re.fullmatch('[a-f0-9]{32}', nonce) is not None, 401, 'request_expired')
            entry = store.registry()['credentials'].get(credential)
            reject(entry is not None and entry['agent_id'] == agent and not entry.get('revoked'), 401, 'credential_denied')
            principal = store.registry()['agents'].get(agent)
            reject(principal is not None and principal.get('enabled'), 403, 'agent_denied')
            signature = mac(bytes.fromhex(entry['secret_hex']), agent, credential, request.method, request.url.path, timestamp, nonce, digest)
            reject(hmac.compare_digest(signature, headers['x-sentinel-mac']), 401, 'invalid_authentication')
            length = int(headers['content-length'])
            limit = MAX_CHUNK if request.method == 'PUT' else MAX_METADATA
            reject(0 <= length <= limit, 413, 'request_limit')
            store.nonce(credential, nonce, now)
            request.state.agent = agent
            request.state.digest = digest
            request.state.length = length
            response = await call_next(request)
            return response
        except Rejected as error:
            return JSONResponse({'error': error.code}, status_code=error.status)
        except (ValueError, KeyError, TypeError):
            return JSONResponse({'error': 'invalid_input'}, status_code=400)
        except (OSError, sqlite3.Error):
            return JSONResponse({'error': 'storage_unavailable'}, status_code=507)
        finally:
            if acquired:
                semaphore.release()

    @app.exception_handler(Rejected)
    async def rejection_handler(request, error):
        return JSONResponse({'error': error.code}, status_code=error.status)

    async def body(request, destination=None):
        total, digest, pieces = 0, hashlib.sha256(), []
        try:
            async with asyncio.timeout(30):
                async for piece in request.stream():
                    total += len(piece)
                    reject(total <= request.state.length, 413, 'request_limit')
                    digest.update(piece)
                    if destination:
                        destination.write(piece)
                    else:
                        pieces.append(piece)
        except ClientDisconnect as error:
            raise Rejected(400, 'interrupted_body') from error
        except TimeoutError as error:
            raise Rejected(408, 'body_timeout') from error
        reject(total == request.state.length and digest.hexdigest() == request.state.digest, 422, 'body_integrity')
        return b''.join(pieces)

    @app.post('/v1/transfers')
    async def initialize(request: Request):
        data = decode(await body(request))
        reject(set(data) == {'descriptor', 'signature'})
        try:
            sig = base64.b64decode(data['signature'], validate=True)
        except (ValueError, TypeError) as error:
            raise Rejected(400, 'invalid_signature') from error
        reject(len(sig) == 64)
        return store.initialize(data['descriptor'], sig, request.state.agent)

    @app.get('/v1/transfers/{sid}')
    async def progress(sid: str, request: Request):
        await body(request)
        object_id(sid)
        return store.status(sid, request.state.agent)

    @app.put('/v1/transfers/{sid}/blocks/{index}')
    async def block(sid: str, index: str, request: Request):
        object_id(sid)
        reject(re.fullmatch(r'0|[1-9][0-9]{0,5}', index) is not None)
        # Authorize ownership before accepting even a bounded temporary body.
        store.status(sid, request.state.agent)
        path = store.reserve_incoming(request.state.length)
        try:
            with path.open('r+b') as stream:
                await body(request, stream)
                stream.flush()
                os.fsync(stream.fileno())
            return store.put(sid, int(index), path, request.state.digest, request.state.agent)
        finally:
            path.unlink(missing_ok=True)

    @app.post('/v1/transfers/{sid}/finalize')
    async def finalize(sid: str, request: Request):
        await body(request)
        return store.finalize(sid, request.state.agent)

    @app.delete('/v1/transfers/{sid}')
    async def cancel(sid: str, request: Request):
        await body(request)
        return store.cancel(sid, request.state.agent)

    return app

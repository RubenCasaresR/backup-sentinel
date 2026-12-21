"""Durable local storage adapter. SQLite is the transfer journal, not a catalog API."""
import base64
from contextlib import contextmanager
import hmac
import os
import sqlite3
import time
import uuid

from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

from sentinel_core.durable import atomic_bytes, sync_dir, sync_tree
from sentinel_remote.common import canonical, decode, descriptor, file_hash, object_id, private_file, private_root, require
from storage.contracts import ObjectKey
from storage.local import LocalCipherRepository


class Rejected(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code


def reject(condition, status=400, code='invalid_input'):
    if not condition:
        raise Rejected(status, code)


class LocalStore:
    def __init__(self, root, registry):
        self.root = private_root(root)
        self.registry_path = private_file(registry)
        for name in ('incomplete', 'complete', 'cancelled', 'incoming'):
            p = self.root / name
            p.mkdir(exist_ok=True, mode=0o700)
            private_root(p)
        self.database = self.root / 'journal.sqlite'
        self.repository = LocalCipherRepository(self.root / 'complete')
        with self.connection() as db:
            db.executescript('''
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS nonces(credential TEXT, nonce TEXT, expires INTEGER, PRIMARY KEY(credential,nonce));
                CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY,agent TEXT,system TEXT,object TEXT,descriptor BLOB,signature BLOB,size INTEGER,offset INTEGER,state TEXT,created REAL,UNIQUE(agent,system,object));
                CREATE TABLE IF NOT EXISTS chunks(session TEXT,idx INTEGER,sha TEXT,size INTEGER,PRIMARY KEY(session,idx),FOREIGN KEY(session) REFERENCES sessions(id));
            ''')
        # Incoming blocks are unauthoritative; no automatic deletion or promotion on startup.
        # Inflight payload tails are truncated to the last durable committed offset on PUT.

    def registry(self):
        return decode(self.registry_path.read_bytes())

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.database, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA synchronous=FULL')
        db.execute('PRAGMA foreign_keys=ON')
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def event(self, event, agent='', session=''):
        line = canonical({'time': int(time.time()), 'event': event, 'agent': agent, 'session': session})
        fd = os.open(self.root / 'events.log', os.O_APPEND | os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)

    def nonce(self, credential, nonce, now):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM nonces WHERE expires < ?', (now,))
            reject(db.execute('SELECT COUNT(*) FROM nonces').fetchone()[0] < 20000, 429, 'request_budget')
            try:
                db.execute('INSERT INTO nonces VALUES(?,?,?)', (credential, nonce, now + 240))
            except sqlite3.IntegrityError as error:
                raise Rejected(409, 'replay') from error

    def verify_descriptor(self, desc, signature):
        descriptor(desc)
        agent = self.registry()['agents'].get(desc['agent_id'])
        reject(agent is not None and agent.get('enabled') is True, 403, 'agent_disabled')
        reject(desc['system_id'] in agent['systems'], 403, 'system_denied')
        key = agent['signing_keys'].get(desc['signing_key_id'])
        reject(key is not None and key.get('active') is True, 403, 'signing_key_denied')
        try:
            public = load_pem_public_key(key['pem'].encode())
            require(isinstance(public, Ed25519PublicKey))
            public.verify(signature, canonical(desc))
        except (InvalidSignature, ValueError, TypeError) as error:
            raise Rejected(403, 'invalid_signature') from error
        return agent

    def writable(self):
        # Real permission denial remains detectable even when the operator runs tests as root.
        reject(self.root.stat().st_mode & 0o200 != 0 and os.access(self.root, os.W_OK), 507, 'storage_unavailable')

    def reserve_incoming(self, length):
        self.writable()
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            directory = self.root / 'incoming'
            used = sum(p.stat().st_size for p in directory.iterdir() if p.is_file())
            reject(used + length <= 64*1024**2, 507, 'temporary_budget')
            path = directory / str(uuid.uuid4())
            with path.open('xb') as stream:
                # Sparse reservation counts against the logical budget before any await.
                stream.truncate(length)
            return path

    def initialize(self, desc, signature, caller):
        self.writable()
        agent = self.verify_descriptor(desc, signature)
        reject(caller == desc['agent_id'], 403, 'agent_denied')
        reject(desc['payload_size'] <= agent['max_payload_bytes'], 413, 'payload_limit')
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT * FROM sessions WHERE agent=? AND system=? AND object=?', (caller, desc['system_id'], desc['object_id'])).fetchone()
            if old:
                reject(old['descriptor'] == canonical(desc) and hmac.compare_digest(old['signature'], signature), 409, 'object_collision')
                return self.status_row(old)
            used = db.execute('SELECT COALESCE(SUM(size),0) FROM sessions WHERE agent=?', (caller,)).fetchone()[0]
            reject(used + desc['payload_size'] <= agent['quota_bytes'], 507, 'quota_exceeded')
            total = db.execute('SELECT COALESCE(SUM(size),0) FROM sessions').fetchone()[0]
            reject(total + desc['payload_size'] <= 12*1024**3, 507, 'global_quota_exceeded')
            count = db.execute("SELECT COUNT(*) FROM sessions WHERE agent=? AND state='receiving'", (caller,)).fetchone()[0]
            reject(count < agent['max_sessions'], 429, 'session_limit')
            reject(db.execute("SELECT COUNT(*) FROM sessions WHERE state='receiving'").fetchone()[0] < 64, 429, 'global_session_limit')
            sid = str(uuid.uuid4())
            stage = self.root / 'incomplete' / sid
            stage.mkdir(mode=0o700)
            atomic_bytes(stage / 'transfer.json', canonical(desc))
            atomic_bytes(stage / 'transfer.sig', signature)
            atomic_bytes(stage / 'payload.part', b'')
            sync_dir(stage.parent)
            db.execute('INSERT INTO sessions VALUES(?,?,?,?,?,?,?,?,?,?)', (sid, caller, desc['system_id'], desc['object_id'], canonical(desc), signature, desc['payload_size'], 0, 'receiving', time.time()))
            row = db.execute('SELECT * FROM sessions WHERE id=?', (sid,)).fetchone()
        self.event('initialized', caller, sid)
        return self.status_row(row)

    def row(self, db, sid, caller):
        object_id(sid)
        row = db.execute('SELECT * FROM sessions WHERE id=? AND agent=?', (sid, caller)).fetchone()
        reject(row is not None, 404, 'session_not_found')
        return row

    def status_row(self, row):
        return {'session_id': row['id'], 'object_id': row['object'], 'state': row['state'], 'offset': row['offset'], 'size': row['size'], 'descriptor': decode(row['descriptor']), 'signature': base64.b64encode(row['signature']).decode(), 'verification_scope': 'authenticated_ciphertext_only; not decrypted or restored'}

    def completed(self, row):
        from pathlib import Path
        return Path(self.repository.locate(ObjectKey(row['agent'], row['system'], row['object'])))

    def reconcile(self, db, row):
        target = self.completed(row)
        if row['state'] == 'receiving' and target.exists():
            # Crash after durable rename, before journal commit: recover the acknowledgement.
            reject((target / 'transfer.json').read_bytes() == row['descriptor'] and (target / 'transfer.sig').read_bytes() == row['signature'], 409, 'stored_collision')
            desc = decode(row['descriptor'])
            reject((target / 'payload.age').stat().st_size == row['size'] and file_hash(target / 'payload.age') == desc['payload_sha256'], 409, 'stored_corruption')
            sync_tree(target)
            sync_dir(target.parent)
            sync_dir(target.parent.parent)
            db.execute("UPDATE sessions SET state='remote_verified',offset=size WHERE id=?", (row['id'],))
            row = self.row(db, row['id'], row['agent'])
        return row

    def status(self, sid, caller):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            return self.status_row(self.reconcile(db, self.row(db, sid, caller)))

    def put(self, sid, index, path, sha, caller):
        self.writable()
        size = path.stat().st_size
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self.reconcile(db, self.row(db, sid, caller))
            desc = decode(row['descriptor'])
            existing = db.execute('SELECT * FROM chunks WHERE session=? AND idx=?', (sid, index)).fetchone()
            if existing:
                reject(existing['sha'] == sha and existing['size'] == size, 409, 'block_collision')
                return self.status_row(row)
            reject(row['state'] == 'receiving', 409, 'session_closed')
            reject(index * desc['chunk_size'] == row['offset'], 409, 'unexpected_block')
            expected = min(desc['chunk_size'], row['size'] - row['offset'])
            reject(size == expected and size > 0, 400, 'block_size')
            payload = self.root / 'incomplete' / sid / 'payload.part'
            fd = os.open(payload, os.O_WRONLY | os.O_NOFOLLOW)
            try:
                os.ftruncate(fd, row['offset'])
                os.lseek(fd, row['offset'], os.SEEK_SET)
                with path.open('rb') as source, os.fdopen(fd, 'wb', closefd=False) as output:
                    while chunk := source.read(1024*1024):
                        output.write(chunk)
                    output.flush()
                    os.fsync(fd)
            finally:
                os.close(fd)
            db.execute('INSERT INTO chunks VALUES(?,?,?,?)', (sid, index, sha, size))
            db.execute('UPDATE sessions SET offset=offset+? WHERE id=?', (size, sid))
            result = self.status_row(self.row(db, sid, caller))
        self.event('block_committed', caller, sid)
        return result

    def finalize(self, sid, caller):
        self.writable()
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self.reconcile(db, self.row(db, sid, caller))
            if row['state'] == 'remote_verified':
                return self.status_row(row)
            reject(row['state'] == 'receiving' and row['offset'] == row['size'], 409, 'incomplete_transfer')
            desc = decode(row['descriptor'])
            self.verify_descriptor(desc, row['signature'])
            stage = self.root / 'incomplete' / sid
            payload = stage / 'payload.part'
            if not payload.exists():
                payload = stage / 'payload.age'  # crash after internal rename, before publication
            reject(payload.stat().st_size == row['size'] and file_hash(payload) == desc['payload_sha256'], 422, 'payload_integrity')
            with payload.open('rb') as stream:
                magic = b'age-encryption.org/v1\n'
                reject(stream.read(len(magic)) == magic, 422, 'cipher_format')
            if payload.name == 'payload.part':
                os.rename(payload, stage / 'payload.age')
            atomic_bytes(stage / 'receipt.json', canonical({'format': 1, 'session_id': sid, 'object_id': row['object'], 'state': 'remote_verified', 'payload_sha256': desc['payload_sha256'], 'received_at': int(time.time()), 'decrypted': False, 'restored': False}))
            self.repository.publish_verified(stage, ObjectKey(row['agent'], row['system'], row['object']))
            db.execute("UPDATE sessions SET state='remote_verified' WHERE id=?", (sid,))
            result = self.status_row(self.row(db, sid, caller))
        self.event('ciphertext_verified', caller, sid)
        return result

    def cancel(self, sid, caller):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self.reconcile(db, self.row(db, sid, caller))
            reject(row['state'] != 'remote_verified', 409, 'completed_backup_retained')
            if row['state'] != 'cancelled':
                # Retain reservation and partial bytes; cancellation cannot bypass quotas.
                db.execute("UPDATE sessions SET state='cancelled' WHERE id=?", (sid,))
            return self.status_row(self.row(db, sid, caller))

#!/usr/bin/env python3
"""Generate private, project-only LAB keys/config; never replace existing private keys."""
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sentinel_core.durable import atomic_bytes


def run(args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def setup(port=9443):
    os.umask(0o077)
    root = ROOT / '.lab/phase2'
    for name in ('offline', 'receiver', 'tls', 'sender-a', 'sender-b', 'recovery', 'spool-a', 'spool-b', 'remote', 'decoded', 'fixtures'):
        (root / name).mkdir(parents=True, exist_ok=True, mode=0o700)
    ca_key, ca_cert = root/'offline/ca.key', root/'tls/ca.crt'
    if not ca_key.exists():
        run(['openssl', 'req', '-x509', '-newkey', 'rsa:3072', '-nodes', '-keyout', str(ca_key), '-out', str(ca_cert), '-days', '30', '-subj', '/CN=Backup Sentinel LAB CA'])
    server_key, server_cert = root/'tls/server.key', root/'tls/server.crt'
    if not server_key.exists():
        csr = root/'tls/server.csr'
        extension = root/'tls/extensions.txt'
        atomic_bytes(extension, b'subjectAltName=DNS:receiver,DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=serverAuth\nbasicConstraints=CA:FALSE\n')
        run(['openssl', 'req', '-new', '-newkey', 'rsa:3072', '-nodes', '-keyout', str(server_key), '-out', str(csr), '-subj', '/CN=receiver'])
        run(['openssl', 'x509', '-req', '-in', str(csr), '-CA', str(ca_cert), '-CAkey', str(ca_key), '-CAcreateserial', '-out', str(server_cert), '-days', '14', '-extfile', str(extension)])
    recipients = {}
    for version in ('v1', 'v2'):
        identity = root/'recovery'/f'identity-{version}.agekey'
        if not identity.exists():
            run(['age-keygen', '-o', str(identity)])
        recipients[version] = subprocess.check_output(['age-keygen', '-y', str(identity)]).decode().strip()
    agents, credentials, trust_host, trust_docker = {}, {}, {}, {}
    for letter in ('a', 'b'):
        aid = 'lab-agent' if letter == 'a' else 'lab-agent-b'
        directory = root/f'sender-{letter}'
        public_keys = {}
        for version in ('v1', 'v2'):
            key, public = directory/f'signing-{version}.pem', directory/f'public-{version}.pem'
            if not key.exists():
                run(['openssl', 'genpkey', '-algorithm', 'ED25519', '-out', str(key)])
                run(['openssl', 'pkey', '-in', str(key), '-pubout', '-out', str(public)])
            public_keys['signing-' + version] = {'pem': public.read_text(), 'active': True}
            shutil.copy2(public, root/'recovery'/f'public-{letter}-{version}.pem')
        for version in ('v1', 'v2'):
            path = directory/f'auth-{version}.key'
            if not path.exists():
                atomic_bytes(path, (secrets.token_hex(32)+'\n').encode())
            credentials[aid+'-'+version] = {'agent_id': aid, 'secret_hex': path.read_text().strip(), 'revoked': False}
        agents[aid] = {'enabled': True, 'systems': ['demo'], 'signing_keys': public_keys, 'quota_bytes': 6*1024**3, 'max_payload_bytes': 2*1024**3, 'max_sessions': 12}
        shutil.copy2(ca_cert, directory/'ca.crt')
        for mode in ('host', 'docker'):
            base = directory if mode == 'host' else Path('/remote-config')
            settings = {'profile': 'shared-hosting-v1', 'agent_id': aid, 'systems': ['demo'], 'endpoint': f'https://127.0.0.1:{port}' if mode == 'host' else 'https://receiver:8443', 'ca_file': str(base/'ca.crt'), 'credential_id': aid+'-v1', 'auth_secret': str(base/'auth-v1.key'), 'spool_root': str(root/f'spool-{letter}') if mode == 'host' else '/spool', 'recipient': recipients['v1'], 'encryption_key_id': 'recovery-v1', 'signing_key_id': 'signing-v1', 'signing_key': str(base/'signing-v1.pem'), 'signing_public_key': str(base/'public-v1.pem'), 'chunk_size': 1024*1024, 'max_spool_bytes': 6*1024**3, 'connect_timeout': 2, 'operation_timeout': 60, 'crypto_timeout': 1800, 'attempts': 3}
            atomic_bytes(directory/f'client-{mode}.json', json.dumps(settings, indent=2).encode())
        trust_host[aid] = {'systems': ['demo'], 'signing_keys': {f'signing-{v}': str(root/'recovery'/f'public-{letter}-{v}.pem') for v in ('v1','v2')}}
        trust_docker[aid] = {'systems': ['demo'], 'signing_keys': {f'signing-{v}': f'/keys/public-{letter}-{v}.pem' for v in ('v1','v2')}}
    registry = root/'receiver/registry.json'
    if not registry.exists():
        atomic_bytes(registry, json.dumps({'agents': agents, 'credentials': credentials}, indent=2).encode())
    atomic_bytes(root/'recovery/trust-host.json', json.dumps({'agents': trust_host}).encode())
    atomic_bytes(root/'recovery/trust-docker.json', json.dumps({'agents': trust_docker}).encode())
    atomic_bytes(root/'recovery/recipients.json', json.dumps(recipients).encode())
    # Independent recovery container has no source mount, backup credentials or sender key.
    p1 = ROOT/'.lab/agent'
    if (p1/'restore.cnf').exists():
        shutil.copy2(p1/'restore.cnf', root/'recovery/restore.cnf')
    atomic_bytes(root/'recovery/policy.json', json.dumps({'source_root':'/unavailable-source','backup_root':'/backups','restore_root':'/restore','source_db_host':'source-db','restore_db_host':'restore-db'}).encode())
    atomic_bytes(root/'recovery/config.json', json.dumps({'system_id':'demo','agent_id':'lab-agent','source_root':'/unavailable-source','directories':['public_html','private'],'excludes':[],'backup_root':'/backups','database':'demo','db_options':'/absent.cnf','restore_database':'demo','restore_options':'/keys/restore.cnf'}).encode())
    for path in root.rglob('*'):
        if path.is_file() and path.suffix not in ('.log',):
            path.chmod(0o600)
    print('Phase 2 lab-only material ready; recovery identities remain outside both senders.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=9443)
    setup(parser.parse_args().port)

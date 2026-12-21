"""Established age authenticated encryption + separate per-agent Ed25519 signatures."""
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import uuid

from sentinel_core.durable import atomic_bytes, publish
from sentinel_remote.common import FORMAT, canonical, decode, descriptor, file_hash, private_file, private_root, require

FILES = {'files.tar.gz', 'database.sql.gz', 'manifest.json', 'checksums.sha256', 'execution.log'}


def local_engine():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'agent/lib'))
    import sentinel
    return sentinel


def checked(args):
    result = subprocess.run(args, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    require(result.returncode == 0, 'cryptographic operation rejected')


def sign(path, key, output):
    private_file(key)
    checked(['openssl', 'pkeyutl', '-sign', '-rawin', '-inkey', str(key), '-in', str(path), '-out', str(output)])


def authenticate(sealed, public_key):
    sealed = Path(sealed)
    require({p.name for p in sealed.iterdir()} >= {'payload.age', 'transfer.json', 'transfer.sig'})
    for name in ('payload.age', 'transfer.json', 'transfer.sig'):
        require((sealed / name).is_file() and not (sealed / name).is_symlink())
    data = (sealed / 'transfer.json').read_bytes()
    desc = descriptor(decode(data))
    require(data == canonical(desc))
    require((sealed / 'transfer.sig').stat().st_size == 64)
    checked(['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin', '-inkey', str(public_key), '-in', str(sealed / 'transfer.json'), '-sigfile', str(sealed / 'transfer.sig')])
    payload = sealed / 'payload.age'
    require(payload.stat().st_size == desc['payload_size'] and file_hash(payload) == desc['payload_sha256'])
    return desc


def seal(backup, config, object_uuid=None):
    m = local_engine().verify(backup)
    require(m['agent_id'] == config['agent_id'] and m['system_id'] in config['systems'])
    root = private_root(config['spool_root'])
    oid = object_uuid or str(uuid.uuid4())
    # object_uuid is optional only for explicit idempotent CLI calls; validate always.
    from sentinel_remote.common import object_id
    object_id(oid)
    parent = root / '.incomplete'
    parent.mkdir(mode=0o700, exist_ok=True)
    private_root(parent)
    stage = parent / oid
    stage.mkdir(mode=0o700)
    files = [Path(backup) / n for n in sorted(FILES)]
    estimate = sum(p.stat().st_size for p in files) + 131072
    budget = config['max_spool_bytes']
    used = sum(p.stat().st_size for p in root.rglob('*') if p.is_file())
    require(used + estimate <= budget and shutil.disk_usage(root).free > estimate + 16*1024**2, 'spool budget exceeded')
    with (stage / 'payload.age').open('xb') as output:
        process = subprocess.Popen([sys.executable, str(Path(__file__).with_name('age_limit.py')), str(budget-used), str(config['crypto_timeout']), config['recipient']], stdin=subprocess.PIPE, stdout=output, stderr=subprocess.DEVNULL)
        try:
            with tarfile.open(fileobj=process.stdin, mode='w|', format=tarfile.USTAR_FORMAT) as archive:
                for path in files:
                    archive.add(path, arcname=path.name, recursive=False)
            process.stdin.close()
            require(process.wait(timeout=config['crypto_timeout']) == 0, 'encryption failed')
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    payload = stage / 'payload.age'
    desc = descriptor({'format': FORMAT, 'object_id': oid, 'agent_id': m['agent_id'], 'system_id': m['system_id'], 'encryption_key_id': config['encryption_key_id'], 'signing_key_id': config['signing_key_id'], 'payload_size': payload.stat().st_size, 'payload_sha256': file_hash(payload), 'chunk_size': config['chunk_size']})
    atomic_bytes(stage / 'transfer.json', canonical(desc))
    sign(stage / 'transfer.json', config['signing_key'], stage / 'transfer.sig')
    authenticate(stage, config['signing_public_key'])
    publish(stage, root / oid)
    return root / oid


def recover(sealed, trust_path, identity_path, target, max_plaintext_bytes=16*1024**3):
    """No source credentials, original agent, receiver secret or database needed to decrypt."""
    trust = decode(private_file(trust_path).read_bytes())
    raw = descriptor(decode((Path(sealed) / 'transfer.json').read_bytes()))
    key = trust['agents'][raw['agent_id']]['signing_keys'][raw['signing_key_id']]
    require(raw['system_id'] in trust['agents'][raw['agent_id']]['systems'])
    # Trust store contains pinned public PEM paths, including historical signing keys.
    desc = authenticate(sealed, key)
    private_file(identity_path)
    target = Path(target)
    require(target.is_absolute() and target == target.resolve() and not target.exists() and not target.is_symlink())
    private_root(target.parent)
    stage = target.parent / ('.decrypt-' + str(uuid.uuid4()))
    stage.mkdir(mode=0o700)
    seen, total = set(), 0
    process = subprocess.Popen(['age', '-d', '-i', str(identity_path), str(Path(sealed) / 'payload.age')], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        with tarfile.open(fileobj=process.stdout, mode='r|') as archive:
            for entry in archive:
                require(entry.name in FILES and entry.name not in seen and entry.isfile(), 'unsafe encrypted package')
                require(0 <= entry.size <= max_plaintext_bytes)
                total += entry.size
                require(total <= max_plaintext_bytes and shutil.disk_usage(stage).free > entry.size + 16*1024**2, 'recovery budget exceeded')
                seen.add(entry.name)
                with archive.extractfile(entry) as source, (stage / entry.name).open('xb') as destination:
                    shutil.copyfileobj(source, destination, length=1024*1024)
        # Drain the encrypted stream: age must validate its final authenticated chunk.
        while process.stdout.read(1024*1024):
            pass
        require(process.wait(timeout=300) == 0, 'decryption authentication failed')
        require(seen == FILES, 'incomplete encrypted package')
        m = local_engine().verify(stage)
        require(m['agent_id'] == desc['agent_id'] and m['system_id'] == desc['system_id'])
        publish(stage, target)
        return {'state': 'verified', 'backup_id': m['backup_id'], 'object_id': desc['object_id'], 'decoded_backup': str(target), 'database_restored': False}
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        # Failed plaintext is never published or reused; delete only this newly owned UUID.
        if stage.exists():
            shutil.rmtree(stage)

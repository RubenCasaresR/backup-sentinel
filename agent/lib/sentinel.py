"""Strict data/config/archive operations for the Bash orchestrator (stdlib only)."""
import argparse
import configparser
import datetime as dt
import fnmatch
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sentinel_core.durable import publish
from sql_normalize import normalize


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'duplicate JSON key')
            result[key] = value
        return result
    with open(path, encoding='utf-8') as stream:
        return json.load(stream, object_pairs_hook=unique)


def private_file(path):
    p = Path(path)
    require(p.is_file() and not p.is_symlink(), 'options file must be regular')
    require(stat.S_IMODE(p.stat().st_mode) == 0o600, 'options file must have mode 0600')
    require(p.stat().st_uid == os.getuid(), 'options file owner mismatch')


def absolute(path):
    require(isinstance(path, str) and path.startswith('/') and '\n' not in path, 'invalid absolute path')
    p = Path(path)
    require(str(p.resolve()) == path and not p.is_symlink(), 'noncanonical or symlink path')
    return p


def relative(path):
    require(isinstance(path, str) and path and not path.startswith('-'), 'invalid relative path')
    p = PurePosixPath(path)
    require(not p.is_absolute() and str(p) == path and all(x not in ('..', '.') for x in path.split('/')) and '\n' not in path and '\r' not in path, 'unsafe relative path')
    return p


def options(path, host):
    private_file(path)
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(path)
    require(set(parser.sections()) == {'client'}, 'only client options allowed')
    require(set(parser['client']) <= {'host', 'user', 'password', 'protocol', 'port', 'socket'}, 'unsupported client option')
    client = parser['client']
    protocol = client.get('protocol')
    require(client.get('host') == host and protocol in {'tcp', 'socket'}, 'database endpoint not authorized')
    require(bool(client.get('user')) and bool(client.get('password')), 'missing database credential')
    if protocol == 'socket':
        socket_value = client.get('socket')
        socket_path = Path(socket_value) if socket_value else None
        require(
            socket_path is not None
            and socket_path.is_absolute()
            and socket_path.parent == Path(path).parent
            and socket_path.name == 'mariadb.sock',
            'database socket not authorized',
        )
    else:
        require('socket' not in client, 'socket option requires protocol=socket')


def config(config_path, policy_path, recovery=False):
    private_file(policy_path)
    c, p = load(config_path), load(policy_path)
    required = {'system_id', 'agent_id', 'source_root', 'directories', 'excludes', 'backup_root', 'database', 'db_options', 'restore_database', 'restore_options'}
    require(set(c) == required, 'configuration keys invalid')
    require(set(p) == {'source_root', 'backup_root', 'restore_root', 'source_db_host', 'restore_db_host'}, 'policy keys invalid')
    for key in ('system_id', 'agent_id', 'database', 'restore_database'):
        require(isinstance(c[key], str) and re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_-]{0,62}', c[key]), 'invalid identifier')
    roots = [absolute(p[k]) for k in ('source_root', 'backup_root', 'restore_root')]
    for a in roots:
        for b in roots:
            require(a == b or not a.is_relative_to(b), 'policy roots overlap')
    require(len(set(roots)) == 3, 'policy roots must be distinct')
    for key in ('source_root', 'backup_root'):
        require(c[key] == p[key], 'path outside authorized policy')
    require(p['source_db_host'] != p['restore_db_host'], 'restore server must differ from source')
    require(c['database'] == c['restore_database'], 'schema renaming is unsupported; use same name on independent server')
    require(isinstance(c['directories'], list) and c['directories'] and len(set(c['directories'])) == len(c['directories']), 'invalid directory list')
    require(isinstance(c['excludes'], list), 'invalid exclusion list')
    for exclude in c['excludes']:
        relative(exclude)
    for name in c['directories']:
        relative(name)
        if recovery:
            continue
        target = roots[0] / name
        require(target.is_dir() and target.resolve().is_relative_to(roots[0]), 'source directory missing or unauthorized')
        for directory, dirs, files in os.walk(target, followlinks=False):
            for entry in dirs + files:
                f = Path(directory) / entry
                rel = f.relative_to(roots[0]).as_posix()
                if any(fnmatch.fnmatchcase(rel, x) or rel.startswith(x + '/') for x in c['excludes']):
                    if entry in dirs:
                        dirs.remove(entry)
                    continue
                if f.is_symlink():
                    require(not os.readlink(f).startswith('/') and f.resolve().is_relative_to(roots[0]), 'dangerous source symlink')
                else:
                    require(f.is_file() or f.is_dir(), 'special source file rejected')
                    require(os.access(f, os.R_OK), 'source not readable')
    require(roots[1].is_dir() and os.access(roots[1], os.W_OK | os.X_OK), 'backup destination not writable')
    if recovery:
        require(roots[2].is_dir(), 'restore root missing')
    for root in (roots[1:] if recovery else roots[1:2]):
        require(root.stat().st_uid == os.getuid() and stat.S_IMODE(root.stat().st_mode) == 0o700, 'destination roots must be owned and private (0700)')
    system = roots[1] / c['system_id']
    for path in (system, system / '.incomplete', system / 'failed'):
        require(not path.is_symlink(), 'symlink output directory rejected')
        if path.exists():
            require(path.is_dir() and path.stat().st_uid == os.getuid() and stat.S_IMODE(path.stat().st_mode) == 0o700, 'output directory must be owned and private')
    if recovery:
        options(c['restore_options'], p['restore_db_host'])
    else:
        options(c['db_options'], p['source_db_host'])
    return c, p


def digest(path):
    with open(path, 'rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inventory(option_file, database):
    def query(sql):
        result = subprocess.run(['mariadb', '--defaults-file=' + option_file, '--connect-timeout=5', '-N', '-B', database, '-e', sql], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120)
        require(result.returncode == 0, 'database inventory failed')
        return result.stdout

    def identifier(value):
        return '`' + value.replace('`', '``') + '`'

    result = {'tables': {}, 'metadata': {}}
    tables = query("SELECT TABLE_NAME FROM information_schema.tables WHERE table_schema=DATABASE() AND TABLE_TYPE='BASE TABLE' ORDER BY TABLE_NAME").decode().splitlines()
    for table in tables:
        # HEX keeps NULL, text 'NULL', tabs/newlines, encodings and binary data distinct.
        columns = query("SELECT COLUMN_NAME FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=CONVERT(0x" + table.encode().hex() + " USING utf8mb4) ORDER BY ORDINAL_POSITION").decode().splitlines()
        expressions = ["IF(" + identifier(col) + " IS NULL,'N',CONCAT('H',HEX(CAST(" + identifier(col) + " AS BINARY))))" for col in columns]
        rows = query("SELECT CONCAT_WS(','," + ','.join(expressions) + ') FROM ' + identifier(table)).splitlines(keepends=True)
        result['tables'][table] = {'rows': len(rows), 'sha256': hashlib.sha256(b''.join(sorted(rows))).hexdigest()}
    metadata = {
        'columns': 'SELECT TABLE_NAME,COLUMN_NAME,ORDINAL_POSITION,COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT,EXTRA FROM information_schema.columns WHERE table_schema=DATABASE()',
        'views': 'SELECT TABLE_NAME,VIEW_DEFINITION,CHECK_OPTION,SECURITY_TYPE FROM information_schema.views WHERE table_schema=DATABASE()',
        'triggers': 'SELECT TRIGGER_NAME,EVENT_MANIPULATION,EVENT_OBJECT_TABLE,ACTION_TIMING,ACTION_STATEMENT FROM information_schema.triggers WHERE trigger_schema=DATABASE()',
        'routines': 'SELECT ROUTINE_NAME,ROUTINE_TYPE,ROUTINE_DEFINITION,IS_DETERMINISTIC,SQL_DATA_ACCESS,SECURITY_TYPE FROM information_schema.routines WHERE routine_schema=DATABASE()',
        'events': 'SELECT EVENT_NAME,EVENT_DEFINITION,EVENT_TYPE,INTERVAL_VALUE,INTERVAL_FIELD,STATUS FROM information_schema.events WHERE event_schema=DATABASE()',
        'foreign_keys': 'SELECT TABLE_NAME,COLUMN_NAME,CONSTRAINT_NAME,REFERENCED_TABLE_NAME,REFERENCED_COLUMN_NAME,ORDINAL_POSITION FROM information_schema.key_column_usage WHERE table_schema=DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL',
    }
    for name, sql in metadata.items():
        rows = query(sql).splitlines(keepends=True)
        result['metadata'][name] = {'count': len(rows), 'sha256': hashlib.sha256(b''.join(sorted(rows))).hexdigest()}
    # Generic composite foreign-key orphan validation, independent of FOREIGN_KEY_CHECKS.
    foreign = query('SELECT TABLE_NAME,CONSTRAINT_NAME,COLUMN_NAME,REFERENCED_TABLE_NAME,REFERENCED_COLUMN_NAME FROM information_schema.key_column_usage WHERE table_schema=DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL ORDER BY TABLE_NAME,CONSTRAINT_NAME,ORDINAL_POSITION').decode().splitlines()
    groups = {}
    for row in foreign:
        table, constraint, column, parent, referenced = row.split('\t')
        groups.setdefault((table, constraint, parent), []).append((column, referenced))
    for (table, _, parent), cols in groups.items():
        join = ' AND '.join('c.' + identifier(c) + '=p.' + identifier(r) for c, r in cols)
        nonnull = ' AND '.join('c.' + identifier(c) + ' IS NOT NULL' for c, _ in cols)
        count = query('SELECT COUNT(*) FROM ' + identifier(table) + ' c LEFT JOIN ' + identifier(parent) + ' p ON ' + join + ' WHERE ' + nonnull + ' AND p.' + identifier(cols[0][1]) + ' IS NULL').strip()
        require(count == b'0', 'foreign key orphan detected')
    result['foreign_keys_valid'] = True
    return result


def members(path):
    with tarfile.open(path, 'r:gz') as archive:
        entries, expanded = [], 0
        for entry in archive:
            expanded += entry.size
            require(len(entries) < 100000 and expanded <= 4*1024**3 and len(entry.name) <= 4096, 'archive resource budget exceeded')
            entries.append(entry)
        names = set()
        links = set()
        for entry in entries:
            name = entry.name.rstrip('/')
            relative(name)
            require(name not in names, 'duplicate archive member')
            names.add(name)
            require(entry.isfile() or entry.isdir() or entry.issym(), 'unsupported archive entry')
            require(not (entry.mode & 0o7000), 'special permission bits rejected')
            if entry.issym():
                require(entry.linkname and not entry.linkname.startswith('/'), 'absolute symlink rejected')
                target = os.path.normpath(str(PurePosixPath(name).parent / entry.linkname))
                require(target != '..' and not target.startswith('../'), 'escaping symlink rejected')
                links.add(name)
        for name in names:
            require(not any(str(parent) in links for parent in PurePosixPath(name).parents), 'symlink ancestor rejected')
        # Resolve every component before '..', matching kernel symlink semantics.
        by_name = {e.name.rstrip('/'): e for e in entries}
        for name in links:
            pending = list(PurePosixPath(name).parts)
            resolved = []
            expansions = 0
            while pending:
                component = pending.pop(0)
                if component in ('', '.'):
                    continue
                if component == '..':
                    require(bool(resolved), 'indirect symlink escape rejected')
                    resolved.pop()
                    continue
                current = '/'.join(resolved + [component])
                require(current in names, 'dangling symlink rejected')
                if current in links:
                    expansions += 1
                    require(expansions <= 40, 'symlink cycle rejected')
                    pending = by_name[current].linkname.split('/') + pending
                else:
                    require(not pending or by_name[current].isdir(), 'symlink target parent is not directory')
                    resolved.append(component)
        return entries


def verify(path, staging=False):
    base = absolute(str(Path(path).absolute()))
    require(base.is_dir(), 'backup missing')
    require('failed' not in base.parts and (staging or '.incomplete' not in base.parts), 'unpublished backup rejected')
    for name in ('manifest.json', 'checksums.sha256'):
        require((base / name).is_file() and not (base / name).is_symlink(), 'metadata must be regular')
    m = load(base / 'manifest.json')
    require(m.get('schema_version') == 1 and m.get('status') == 'complete' and m.get('verification') == 'passed', 'manifest is not complete')
    require(re.fullmatch(r'[0-9a-f-]{36}', m.get('backup_id', '')) is not None, 'invalid backup id')
    uuid.UUID(m['backup_id'])
    for key in ('system_id', 'agent_id'):
        require(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_-]{0,62}', m.get(key, '')) is not None, 'manifest identifier invalid')
    for key in ('started_at', 'finished_at'):
        require(m[key].endswith('Z'), 'manifest time not UTC')
        dt.datetime.fromisoformat(m[key].replace('Z', '+00:00'))
    require(isinstance(m['duration_seconds'], (int, float)) and m['duration_seconds'] >= 0, 'invalid duration')
    require(m['type'] == 'files+database' and isinstance(m['warnings'], list) and m['errors'] == [], 'manifest metadata invalid')
    require(isinstance(m['tools'], dict) and m['consistency']['cross_resource_atomic'] is False, 'invalid consistency metadata')
    require(isinstance(m.get('database_inventory'), dict) and m['database_inventory'].get('foreign_keys_valid') is True, 'missing database inventory')
    require(isinstance(m['directories'], list) and m['directories'], 'missing file scope')
    for name in m['directories']:
        relative(name)
    expected = {'files.tar.gz', 'database.sql.gz', 'execution.log'}
    require(isinstance(m['artifacts'], list) and len(m['artifacts']) == 3, 'invalid artifacts')
    require({a['name'] for a in m['artifacts']} == expected, 'unexpected artifacts')
    require({f.name for f in base.iterdir()} == expected | {'manifest.json', 'checksums.sha256'}, 'unexpected or partial backup contents')
    sums = []
    for artifact in m['artifacts']:
        f = base / artifact['name']
        require(f.is_file() and not f.is_symlink(), 'artifact not regular')
        require(f.stat().st_size == artifact['size'] and artifact['size'] > 0, 'artifact size mismatch')
        require(digest(f) == artifact['sha256'], 'artifact checksum mismatch')
        sums.append(f"{artifact['sha256']}  {artifact['name']}\n")
    require((base / 'checksums.sha256').read_text() == ''.join(sums), 'checksums manifest mismatch')
    for name in ('manifest.json', 'checksums.sha256'):
        require(not (base / name).is_symlink(), 'symlink metadata rejected')
    for name in ('files.tar.gz', 'database.sql.gz'):
        with gzip.open(base / name, 'rb') as stream:
            expanded = 0
            while chunk := stream.read(1024 * 1024):
                expanded += len(chunk)
                require(expanded <= 4*1024**3, 'gzip resource budget exceeded')
    entries = members(base / 'files.tar.gz')
    for entry in entries:
        require(any(entry.name.rstrip('/') == d or entry.name.startswith(d + '/') for d in m['directories']), 'archive outside declared scope')
    with gzip.open(base / 'database.sql.gz', 'rb') as stream:
        tail = b''
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            tail = (tail + chunk)[-4096:]
    require(b'-- Dump completed on ' in tail, 'incomplete SQL dump')
    return m


def manifest_data(c, base, started, backup_id, tools, database_inventory):
    base = Path(base)
    artifacts = [{'name': n, 'size': (base / n).stat().st_size, 'sha256': digest(base / n)} for n in ('files.tar.gz', 'database.sql.gz', 'execution.log')]
    end = dt.datetime.now(dt.timezone.utc)
    start = dt.datetime.fromisoformat(started.replace('Z', '+00:00'))
    m = {'schema_version': 1, 'backup_id': backup_id, 'system_id': c['system_id'], 'agent_id': c['agent_id'], 'started_at': started, 'finished_at': end.isoformat().replace('+00:00', 'Z'), 'type': 'files+database', 'status': 'complete', 'duration_seconds': (end - start).total_seconds(), 'directories': c['directories'], 'artifacts': artifacts, 'tools': tools, 'warnings': ['No simultaneous atomic consistency between files and database; no concurrent DDL permitted.'], 'errors': [], 'verification': 'passed', 'consistency': {'database': 'InnoDB single transaction; routines/events metadata outside row snapshot', 'files': 'live filesystem; tar changes cause failure', 'cross_resource_atomic': False}}
    m['database_inventory'] = database_inventory
    return m


def manifest(args):
    base = Path(args.path)
    m = manifest_data(load(args.config), base, args.started, args.id, load(args.tools), load(base / 'inventory.json'))
    artifacts = m['artifacts']
    (base / 'manifest.json').write_text(json.dumps(m, indent=2) + '\n')
    (base / 'checksums.sha256').write_text(''.join(f"{a['sha256']}  {a['name']}\n" for a in artifacts))


def extract(args):
    m = verify(args.path)
    c, p = config(args.config, args.policy, recovery=True)
    require(m['system_id'] == c['system_id'], 'backup system mismatch')
    root = absolute(p['restore_root'])
    target = absolute(args.target)
    require(target != root and target.is_relative_to(root), 'restore target outside isolated root')
    require(not target.exists(), 'restore target already exists')
    require(target.parent == root, 'restore target must be direct child of authorized root')
    entries = members(Path(args.path) / 'files.tar.gz')
    target.mkdir(mode=0o700)
    with tarfile.open(Path(args.path) / 'files.tar.gz', 'r:gz') as archive:
        for entry in entries:
            dest = target / entry.name
            dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if entry.isdir():
                dest.mkdir(exist_ok=True, mode=0o700)
            elif entry.isfile():
                with archive.extractfile(entry) as src, dest.open('xb') as out:
                    shutil.copyfileobj(src, out)
                dest.chmod(entry.mode & 0o777)
                os.utime(dest, (entry.mtime, entry.mtime))
        for entry in entries:
            if entry.issym():
                (target / entry.name).symlink_to(entry.linkname)
        for entry in reversed(entries):
            if entry.isdir():
                (target / entry.name).chmod(entry.mode & 0o777)
    # Compare every restored member with the verified archive, not the possibly changed source.
    with tarfile.open(Path(args.path) / 'files.tar.gz', 'r:gz') as archive:
        for entry in entries:
            dest = target / entry.name
            if entry.isfile():
                with archive.extractfile(entry) as stream:
                    require(hashlib.file_digest(stream, 'sha256').hexdigest() == digest(dest), 'restored file mismatch')
            if not entry.issym():
                require(stat.S_IMODE(dest.stat().st_mode) == entry.mode & 0o777, 'restored permission mismatch')
    print(json.dumps({'files_verified': len(entries), 'backup_id': m['backup_id']}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['config', 'manifest', 'verify', 'extract', 'normalize-sql', 'inventory', 'check-database', 'publish'])
    parser.add_argument('--staging', action='store_true')
    parser.add_argument('--recovery', action='store_true')
    for key in ('config', 'policy', 'path', 'started', 'id', 'tools', 'target', 'options', 'database'):
        parser.add_argument('--' + key)
    args = parser.parse_args()
    if args.command in ('inventory', 'check-database'):
        data = inventory(args.options, args.database)
        if args.command == 'check-database':
            require(data == verify(args.path)['database_inventory'], 'recovered database differs from recorded inventory')
        print(json.dumps(data, sort_keys=True))
    elif args.command == 'normalize-sql':
        normalize(sys.stdin.buffer, sys.stdout.buffer)
    elif args.command == 'publish':
        verify(args.path, staging=True)
        publish(args.path, args.target)
    elif args.command == 'config':
        c, _ = config(args.config, args.policy, recovery=args.recovery)
        print(json.dumps(c))
    elif args.command == 'manifest':
        manifest(args)
    elif args.command == 'verify':
        print(json.dumps(verify(args.path, args.staging)))
    else:
        extract(args)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, AttributeError, tarfile.TarError, EOFError, configparser.Error, subprocess.SubprocessError):
        # Never print exception text: parsers and filesystem errors may contain secrets.
        print('sentinel: validation or integrity failure', file=sys.stderr)
        sys.exit(2)

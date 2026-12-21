#!/usr/bin/env python3
"""Generate ONLY local laboratory configuration, never overwrite existing secrets."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.umask(0o077)
lab = ROOT / '.lab'
lab.mkdir(mode=0o700, exist_ok=True)
(lab / 'agent').mkdir(mode=0o700, exist_ok=True)
files = {
    'root-password': 'lab-root-fictional\n',
    'root-client': '[client]\nuser=root\npassword=lab-root-fictional\n',
    'backup.cnf': '[client]\nhost=source-db\nuser=sentinel_backup\npassword=lab-backup-fictional\nprotocol=tcp\n',
    'restore.cnf': '[client]\nhost=restore-db\nuser=sentinel_restore\npassword=lab-restore-fictional\nprotocol=tcp\n',
    'policy.json': json.dumps({'source_root': '/source', 'backup_root': '/backups', 'restore_root': '/restore', 'source_db_host': 'source-db', 'restore_db_host': 'restore-db'}, indent=2),
    'config.json': json.dumps({'system_id': 'demo', 'agent_id': 'lab-agent', 'source_root': '/source', 'directories': ['public_html', 'private'], 'excludes': ['public_html/cache'], 'backup_root': '/backups', 'database': 'demo', 'db_options': '/config/backup.cnf', 'restore_database': 'demo', 'restore_options': '/config/restore.cnf'}, indent=2),
}
for name, value in files.items():
    path = lab / name if name in ('root-password', 'root-client') else lab / 'agent' / name
    if not path.exists():
        path.write_text(value)
        path.chmod(0o600)
print('Laboratory configuration ready in .lab/ (fictitious credentials, mode 0600).')

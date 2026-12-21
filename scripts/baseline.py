#!/usr/bin/env python3
"""Preserve existing source and evidence once; no secrets, staging or Git changes."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
os.umask(0o077)
target = ROOT / 'docs/testing/phase-1-baseline.json'
if target.exists():
    raise SystemExit('Baseline already exists; refusing to replace it.')
names = subprocess.check_output(['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z'], cwd=ROOT).decode().split('\0')
names = sorted(n for n in names if n and n != 'scripts/baseline.py')
files = {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in names}
lab = ROOT / '.lab'
lab.mkdir(mode=0o700, exist_ok=True)
with tarfile.open(lab / 'phase1-baseline.tar.gz', 'x:gz') as archive:
    for name in names:
        archive.add(ROOT / name, arcname=name, recursive=False)
data = {'captured_at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'files': files,
        'archive_sha256': hashlib.sha256((lab / 'phase1-baseline.tar.gz').read_bytes()).hexdigest(),
        'git_status': subprocess.check_output(['git', 'status', '--short', '--branch'], cwd=ROOT).decode(),
        'git_diff': subprocess.check_output(['git', 'diff'], cwd=ROOT).decode(),
        'git_cached_diff': subprocess.check_output(['git', 'diff', '--cached'], cwd=ROOT).decode()}
target.write_text(json.dumps(data, indent=2) + '\n')
print(f'Baseline captured: {len(files)} files; private source archive in .lab/.')

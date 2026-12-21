#!/usr/bin/env python3
"""Release hygiene checks within this project; print no private material."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess

ROOT=Path(__file__).resolve().parents[1]
names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
names=[n for n in names if n and (ROOT/n).is_file()]
issues=[]
for name in names:
    path=ROOT/name
    assert path.resolve().is_relative_to(ROOT)
    data=path.read_bytes()
    if path.suffix=='.md':
        for match in re.finditer(r'\[[^\]]*\]\(([^)]+)\)',data.decode()):
            target=match[1].split('#')[0]
            if not target or '://' in target or target.startswith('mailto:'):
                continue
            if not (path.parent/target).exists():
                issues.append('broken Markdown target in '+name+': '+target)
    if path.suffix in ('.py','.md','.yaml','.txt','.lock'):
        if any(line.rstrip(b' \t')!=line for line in data.splitlines()):
            issues.append('trailing whitespace in '+name)
secrets=[]
for base in (ROOT/'.lab/phase2/sender-a',ROOT/'.lab/phase2/sender-b',ROOT/'.lab/phase2/recovery'):
    for path in base.iterdir():
        if path.suffix in ('.key','.agekey') or path.name.startswith('signing-'):
            assert stat.S_IMODE(path.stat().st_mode)==0o600
            secrets.append(path.read_bytes().strip())
            if path.suffix=='.agekey':
                secrets.extend(line for line in path.read_bytes().splitlines() if line.startswith(b'AGE-SECRET-KEY-'))
for name in names:
    data=(ROOT/name).read_bytes()
    if any(value and value in data for value in secrets):
        issues.append('private key/credential material in public file '+name)
for name in ('agent/bin/backup-sentinel','agent/bin/sentinel-remote','agent/bin/sentinel-publish','agent/bin/neubox-preflight'):
    if not os.access(ROOT/name,os.X_OK):
        issues.append('executable bit missing: '+name)
baseline=json.loads((ROOT/'docs/testing/phase-1-baseline.json').read_text())
for name in ('tests/run.py','docs/testing/phase-1-evidence.json','docs/testing/phase-1-test-report.md','docs/releases/phase-1-report.md'):
    assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==baseline['files'][name], 'historical source/evidence changed'
data={'public_files_reviewed':len(names),'original_suite_and_historical_evidence_unchanged':True,'secret_values_checked':len(secrets),'issues':issues}
(ROOT/'.lab/phase2/workspace-review.json').write_text(json.dumps(data,indent=2)+'\n')
print(json.dumps(data))
raise SystemExit(bool(issues))

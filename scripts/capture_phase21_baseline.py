#!/usr/bin/env python3
"""Capture a non-destructive source/evidence baseline before Local-First changes."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile

ROOT=Path(__file__).resolve().parents[1]
os.umask(0o077)
lab=ROOT/'.lab/phase21'
lab.mkdir(mode=0o700,exist_ok=True)
target=ROOT/'docs/testing/phase-2.1-baseline.json'
if target.exists():
    raise SystemExit('Baseline already exists; refusing overwrite')
names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
names=sorted(n for n in names if n and n!='scripts/capture_phase21_baseline.py')
with tarfile.open(lab/'baseline.tar.gz','x:gz') as archive:
    for name in names:
        archive.add(ROOT/name,arcname=name,recursive=False)
hashes={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in names}
previous=lab/'prior-evidence'
previous.mkdir(mode=0o700)
for name,path in {'phase1-results.json':'.lab/test-results.json','phase2-junit.xml':'.lab/phase2/junit.xml','phase2-performance.json':'.lab/phase2/performance.json','phase2-security.json':'.lab/phase2/security-review.json'}.items():
    if (ROOT/path).exists():
        shutil.copy2(ROOT/path,previous/name)
def run(args,encoding='utf-8'):
    p=subprocess.run(args,cwd=ROOT,check=False,capture_output=True,timeout=30)
    return {'returncode':p.returncode,'stdout':p.stdout.decode(encoding,errors='replace'),'stderr':p.stderr.decode(encoding,errors='replace')}
data={'captured_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':hashes,'archive_sha256':hashlib.sha256((lab/'baseline.tar.gz').read_bytes()).hexdigest(),
      'environment':{'windows_identity':run(['whoami.exe']),'wsl':run(['wsl.exe','--list','--verbose'],'utf-16le'),'linux_identity':run(['id']),'docker':run(['docker','version']),'context':run(['docker','context','show']),'compose':run(['docker','compose','version']),'lab_resources':run(['docker','compose','-p','backup-sentinel-lab','ps','-a']),'space':run(['df','-B1','.'])},'git_status':run(['git','status','--short','--branch']),'git_diff':run(['git','diff'])}
target.write_text(json.dumps(data,indent=2)+'\n')
print(f'Preserved {len(names)} public files and previous private test outputs.')

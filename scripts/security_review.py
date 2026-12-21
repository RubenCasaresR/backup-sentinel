#!/usr/bin/env python3
"""Execute scoped static/dependency checks and retain actual return codes and findings."""
import ast
import datetime
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
os.umask(0o077)
OUT=ROOT/'.lab/phase2'
os.environ['PIP_CACHE_DIR']=str(ROOT/'.lab/cache/pip')
os.environ['XDG_CACHE_HOME']=str(ROOT/'.lab/cache')
os.environ['PATH']=str(Path(sys.executable).parent)+':'+str(ROOT/'.lab/tools/usr/bin')+':'+os.environ['PATH']
records=[]


def run(name,args):
    p=subprocess.run(args,cwd=ROOT,check=False,text=True,capture_output=True,timeout=180)
    records.append({'name':name,'command':args,'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
    return p


names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
parsed=0
for name in names:
    if name.endswith('.py'):
        ast.parse((ROOT/name).read_text(),filename=name)
        parsed+=1
records.append({'name':'Python AST all project source','returncode':0,'files':parsed})
for path in ('agent/bin/backup-sentinel','agent/bin/sentinel-remote','agent/bin/sentinel-publish','agent/bin/neubox-preflight'):
    run('bash -n '+path,['bash','-n',path])
run('ShellCheck',['shellcheck','agent/bin/backup-sentinel','agent/bin/sentinel-remote','agent/bin/sentinel-publish','agent/bin/neubox-preflight'])
run('Ruff correctness',['ruff','check','--isolated','--select','E4,E9,F','--ignore','E402','sentinel_core','sentinel_remote','sentinel_pull','receiver','storage','agent/lib','scripts','tests/test_phase2.py','tests/docker_phase2.py'])
run('Bandit unfiltered',['bandit','-r','sentinel_core','sentinel_remote','sentinel_pull','receiver','storage','agent/lib','-f','json','-o',str(OUT/'bandit.json')])
run('Python package advisory audit',[sys.executable,'-m','pip_audit','--format','json','--output',str(OUT/'dependency-audit.json')])
run('pip check',[sys.executable,'-m','pip','check'])
run('Git secret exclusions',['git','check-ignore','.lab/phase2/sender-a/auth-v1.key','.lab/phase2/recovery/identity-v1.agekey','.lab/phase2/receiver/registry.json','execution.log','backups/sample/files.tar.gz'])
run('Passive transfer-only profile',['bash','agent/bin/neubox-preflight','transfer-only-v1'])
docker=shutil.which('docker.exe') or shutil.which('docker')
if docker:
    run('Compose configuration validation',[docker,'compose','-p','backup-sentinel-lab','config','--quiet'])
packages={d.metadata['Name']:d.version for d in importlib.metadata.distributions()}
freeze=subprocess.check_output([sys.executable,'-m','pip','freeze']).decode()
(ROOT/'requirements-phase2.lock').write_text(freeze)
# Resolve a central-only lock without installing test/analysis packages in the receiver.
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
resolved={}
def dependencies(name):
    name=canonicalize_name(name)
    if name in resolved:
        return
    distribution=importlib.metadata.distribution(name)
    resolved[name]=distribution.version
    for text in distribution.requires or []:
        req=Requirement(text)
        if req.marker is None or req.marker.evaluate({'extra':''}):
            dependencies(req.name)
for name in ('fastapi','uvicorn','cryptography','pip'):
    dependencies(name)
(ROOT/'receiver/requirements.lock').write_text(''.join(name+'=='+version+'\n' for name,version in sorted(resolved.items())))
data={'executed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'checks':records,'packages':packages,
      'bandit':json.loads((OUT/'bandit.json').read_text()),'dependency_audit':json.loads((OUT/'dependency-audit.json').read_text())}
(OUT/'security-review.json').write_text(json.dumps(data,indent=2))
for record in records:
    print(record['name'],record['returncode'])
print('Bandit findings are retained unfiltered for manual triage; not relabeled as a clean scan.')

#!/usr/bin/env python3
"""Real capture -> FTPS pull -> host repository -> independent files/MariaDB recovery."""
import argparse
import json
from pathlib import Path
import subprocess
import uuid

ROOT=Path(__file__).resolve().parents[1]
C=['docker','compose','-p','backup-sentinel-lab','--profile','local']


def command(*arguments):
    result=subprocess.run(C+list(arguments),cwd=ROOT,check=True,capture_output=True,text=True,timeout=300)
    return result.stdout.strip()


def run(case):
    command('stop','download-worker')
    captured=json.loads(command('exec','-T','publisher-a','agent/bin/sentinel-publish','capture','--config','/producer-config/publish-docker.json'))
    result=json.loads(command('run','--rm','--no-deps','download-worker','python','-m','sentinel_pull.cli','once','--config','/worker-config/worker-docker.json'))
    assert result['failures']==0,result
    received=next(item for account in result['accounts'] for item in account['results'] if item['object_id']==captured['object_id'])
    assert received['state'] in ('verified','already_verified')
    offline=case==26
    command('exec','-T','restore-db','mariadb','--defaults-file=/run/secrets/root_client','-e','DROP DATABASE IF EXISTS demo; CREATE DATABASE demo;')
    if offline:
        command('stop','ftps','source-db','publisher-a')
    try:
        token=str(uuid.uuid4())
        decoded='/backups/pull-'+token
        verified=json.loads(command('exec','-T','local-recovery','agent/bin/sentinel-remote','recover','--sealed',received['path'],'--trust','/keys/trust.json','--identity','/keys/identity-v1.agekey','--target',decoded))
        restored=json.loads(command('exec','-T','local-recovery','agent/bin/backup-sentinel','restore','--backup',decoded,'--target','/restore/pull-'+token,'--config','/keys/config.json','--policy','/keys/policy.json'))
        assert verified['state']=='verified' and restored['status']=='restored'
        assert restored['database_inventory']['foreign_keys_valid']
        assert restored['files']['backup_id']==verified['backup_id']
        mounts=command('exec','-T','local-recovery','python3','-c','from pathlib import Path; assert not Path("/source").exists(); assert not Path("/producer-config").exists(); assert not Path("/worker-keys").exists(); print("source-and-producer-keys-absent")')
        evidence={'case':case,'capture':captured,'download':received,'decryption':verified,'restoration':restored,'hosting_services_stopped':offline,'recovery_mount_check':mounts}
        (ROOT/'.lab/phase21'/f'docker-case-{case}.json').write_text(json.dumps(evidence,indent=2))
    finally:
        if offline:
            command('start','--wait','source-db','ftps','publisher-a')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--case',type=int,choices=(25,26,30),required=True)
    run(parser.parse_args().case)

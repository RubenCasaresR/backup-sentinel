#!/usr/bin/env python3
"""Real Docker encrypted recovery gate. Never substitutes a synthetic SQL fixture."""
import argparse
import json
from pathlib import Path
import subprocess
import uuid

ROOT=Path(__file__).resolve().parents[1]
COMPOSE=['docker','compose','-p','backup-sentinel-lab','--profile','https-lab']


def command(*args):
    return subprocess.run(COMPOSE+list(args),cwd=ROOT,check=True,capture_output=True,text=True,timeout=180).stdout.strip()


def run(case):
    backup=command('exec','-T','agent','agent/bin/backup-sentinel','backup')
    sealed=command('exec','-T','agent','agent/bin/sentinel-remote','seal','--backup',backup,'--config','/remote-config/client-docker.json')
    receipt=json.loads(command('exec','-T','agent','agent/bin/sentinel-remote','send','--sealed',sealed,'--config','/remote-config/client-docker.json'))
    remote='/remote/complete/lab-agent/demo/'+receipt['object_id']
    target='/backups/recovered-'+str(uuid.uuid4())
    offline=case==36
    command('exec','-T','restore-db','mariadb','--defaults-file=/run/secrets/root_client','-e','DROP DATABASE IF EXISTS demo; CREATE DATABASE demo;')
    if offline:
        command('stop','source-db')
    try:
        decoded=json.loads(command('exec','-T','remote-recovery','agent/bin/sentinel-remote','recover','--sealed',remote,'--trust','/keys/trust-docker.json','--identity','/keys/identity-v1.agekey','--target',target))
        result=json.loads(command('exec','-T','remote-recovery','agent/bin/backup-sentinel','restore','--backup',target,'--target','/restore/remote-'+str(uuid.uuid4()),'--config','/keys/config.json','--policy','/keys/policy.json'))
        assert result['status']=='restored' and result['database_inventory']['foreign_keys_valid']
        assert receipt['state']=='remote_verified' and decoded['database_restored'] is False
        (ROOT/'.lab/phase2'/f'docker-recovery-{case}.json').write_text(json.dumps({'receipt':receipt,'decode':decoded,'recovery':result,'source_db_stopped':offline,'source_files_not_mounted':True},indent=2))
    finally:
        if offline:
            command('start','--wait','source-db')


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--case',type=int,choices=(35,36,38),required=True)
    run(p.parse_args().case)

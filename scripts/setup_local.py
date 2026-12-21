#!/usr/bin/env python3
"""Local-only lab material. Recovery keys never enter publishers/FTPS/worker mounts."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sentinel_core.durable import atomic_bytes
from sentinel_pull.repository import initialize


def command(args):
    subprocess.run(args,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


def write(path,data):
    if not path.exists():
        atomic_bytes(path,json.dumps(data,indent=2).encode() if not isinstance(data,bytes) else data)


def setup():
    os.umask(0o077)
    base=ROOT/'.lab/phase21'
    for name in ('offline','tls','ftps','publisher-a','publisher-b','export-a','export-a/ready','export-b','export-b/ready','worker-config','worker-keys','recovery-keys','recovery-work','recovery-work/decoded','recovery-work/restored'):
        (base/name).mkdir(mode=0o700,parents=True,exist_ok=True)
    ca_key,ca_cert=base/'offline/ca.key',base/'tls/ca.crt'
    if not ca_key.exists():
        command(['openssl','req','-x509','-newkey','rsa:3072','-nodes','-keyout',str(ca_key),'-out',str(ca_cert),'-days','30','-subj','/CN=Backup Sentinel FTPS LAB CA'])
    server_key,server_cert=base/'tls/server.key',base/'tls/server.crt'
    if not server_key.exists():
        csr=base/'tls/server.csr'; ext=base/'tls/server.ext'
        write(ext,b'subjectAltName=DNS:ftps,DNS:localhost\nextendedKeyUsage=serverAuth\nbasicConstraints=CA:FALSE\n')
        command(['openssl','req','-new','-newkey','rsa:3072','-nodes','-keyout',str(server_key),'-out',str(csr),'-subj','/CN=ftps'])
        command(['openssl','x509','-req','-in',str(csr),'-CA',str(ca_cert),'-CAkey',str(ca_key),'-CAcreateserial','-out',str(server_cert),'-days','14','-extfile',str(ext)])
    ack_private,ack_public=base/'worker-keys/ack-v1.pem',base/'worker-keys/ack-public.pem'
    if not ack_private.exists():
        command(['openssl','genpkey','-algorithm','ED25519','-out',str(ack_private)])
        command(['openssl','pkey','-in',str(ack_private),'-pubout','-out',str(ack_public)])
    recipients=json.loads((ROOT/'.lab/phase2/recovery/recipients.json').read_text())
    server_accounts={}; worker_accounts={'host':[],'docker':[]}; trust={'agents':{}}
    for letter,agent,system in (('a','lab-agent','demo'),('b','lab-agent-b','demo-b')):
        producer=base/f'publisher-{letter}'
        for name in ('signing-v1.pem','public-v1.pem'):
            if not (producer/name).exists():
                shutil.copy2(ROOT/f'.lab/phase2/sender-{letter}'/name,producer/name)
        shutil.copy2(ack_public,producer/'ack-public.pem')
        if not (producer/'backup.cnf').exists():
            shutil.copy2(ROOT/'.lab/agent/backup.cnf',producer/'backup.cnf')
        password=base/'worker-config'/f'ftp-{letter}.secret'
        write(password,(secrets.token_urlsafe(32)+'\n').encode())
        salt=secrets.token_bytes(16)
        server_accounts['lab-'+letter]={'home':str(base/f'export-{letter}/ready'),'enabled':True,'salt':salt.hex(),'password_hash':hashlib.pbkdf2_hmac('sha256',password.read_text().strip().encode(),salt,600000).hex()}
        for version in ('v1','v2'):
            shutil.copy2(ROOT/f'.lab/phase2/sender-{letter}'/f'public-{version}.pem',base/'worker-config'/f'public-{letter}-{version}.pem')
            shutil.copy2(ROOT/f'.lab/phase2/sender-{letter}'/f'public-{version}.pem',base/'recovery-keys'/f'public-{letter}-{version}.pem')
        shutil.copy2(ca_cert,base/'worker-config/ca.crt')
        for mode in ('host','docker'):
            prefix=producer if mode=='host' else Path('/producer-config')
            export=base/f'export-{letter}' if mode=='host' else Path('/exports')
            capture={'system_id':system,'agent_id':agent,'source_root':'/source','directories':['public_html','private'],'excludes':['public_html/cache'],'backup_root':str(export),'database':'demo','db_options':str(prefix/'backup.cnf'),'restore_database':'demo','restore_options':'/absent-restore.cnf'}
            policy={'source_root':'/source','backup_root':str(export),'restore_root':'/unavailable-restore','source_db_host':'source-db','restore_db_host':'restore-db'}
            write(producer/f'capture-{mode}.json',capture); write(producer/f'policy-{mode}.json',policy)
            publish={'format':1,'root':str(export),'capture_config':str(prefix/f'capture-{mode}.json'),'capture_policy':str(prefix/f'policy-{mode}.json'),'recipient':recipients['v1'],'encryption_key_id':'recovery-v1','signing_key_id':'signing-v1','signing_private_key':str(prefix/'signing-v1.pem'),'signing_public_key':str(prefix/'public-v1.pem'),'ack_public_key':str(prefix/'ack-public.pem'),'reservation':'posix-fallocate','max_temp_bytes':512*1024**2,'max_pending':3,'limits':{'files':16*1024**2,'database':64*1024**2,'ciphertext':84*1024**2},'timeout':300}
            write(producer/f'publish-{mode}.json',publish)
            local_prefix=base/'worker-config' if mode=='host' else Path('/worker-config')
            worker_accounts[mode].append({'id':'account-'+letter,'agent_id':agent,'system_id':system,'host':'localhost' if mode=='host' else 'ftps','port':2121,'username':'lab-'+letter,'password_file':str(local_prefix/f'ftp-{letter}.secret'),'ca_file':str(local_prefix/'ca.crt'),'remote_root':'/','signing_keys':{'signing-'+v:str(local_prefix/f'public-{letter}-{v}.pem') for v in ('v1','v2')},'max_object_bytes':2*1024**3,'block_bytes':256*1024,'attempts':3,'timeout':10,'max_age_seconds':366*86400})
        trust['agents'][agent]={'systems':[system],'signing_keys':{'signing-'+v:'/keys/public-'+letter+'-'+v+'.pem' for v in ('v1','v2')}}
    for mode in ('host','docker'):
        accounts={u:dict(record) for u,record in server_accounts.items()}
        if mode=='docker':
            accounts['lab-a']['home']='/srv/a'; accounts['lab-b']['home']='/srv/b'
        config={'host':'127.0.0.1' if mode=='host' else '0.0.0.0','port':2121,'passive_first':32100,'passive_last':32115,'certfile':str(base/'tls/server.crt') if mode=='host' else '/ftps-tls/server.crt','keyfile':str(base/'tls/server.key') if mode=='host' else '/ftps-tls/server.key','accounts':accounts,'rest_supported':True}
        write(base/'ftps'/f'server-{mode}.json',config)
    volume_path=base/'worker-config/volume-id.json'
    write(volume_path,{'id':str(uuid.uuid4())})
    volume={'kind':'wsl','volume_id':json.loads(volume_path.read_text())['id']}
    repo=ROOT/'.lab/local-repository'
    initialize(repo,volume)
    for mode in ('host','docker'):
        cfg={'format':1,'repository':{'root':str(repo) if mode=='host' else '/repository','max_bytes':8*1024**3,'reserve_bytes':256*1024**2,'volume':volume},'accounts':worker_accounts[mode],'concurrency':2,'ack_private_key':str(ack_private) if mode=='host' else '/worker-keys/ack-v1.pem'}
        write(base/'worker-config'/f'worker-{mode}.json',cfg)
    for name in ('identity-v1.agekey','identity-v2.agekey','restore.cnf'):
        if not (base/'recovery-keys'/name).exists():
            shutil.copy2(ROOT/'.lab/phase2/recovery'/name,base/'recovery-keys'/name)
    write(base/'recovery-keys/trust.json',trust)
    write(base/'recovery-keys/config.json',{'system_id':'demo','agent_id':'lab-agent','source_root':'/unavailable-source','directories':['public_html','private'],'excludes':[],'backup_root':'/backups','database':'demo','db_options':'/absent.cnf','restore_database':'demo','restore_options':'/keys/restore.cnf'})
    write(base/'recovery-keys/policy.json',{'source_root':'/unavailable-source','backup_root':'/backups','restore_root':'/restore','source_db_host':'source-db','restore_db_host':'restore-db'})
    print('Local-first lab material prepared. No remote deletion or recovery keys in producer/worker.')


if __name__=='__main__':
    setup()

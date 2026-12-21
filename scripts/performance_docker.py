#!/usr/bin/env python3
"""Full files+MariaDB progressive benchmark. Requires the real Docker laboratory."""
import argparse
import datetime
import json
from pathlib import Path
import subprocess
import time
import uuid

ROOT=Path(__file__).resolve().parents[1]
C=['docker','compose','-p','backup-sentinel-lab','--profile','https-lab']


def command(*args):
    return subprocess.run(C+list(args),cwd=ROOT,check=True,capture_output=True,text=True,timeout=1800).stdout.strip()


def timed(service,label,args):
    name='time-'+label+'-'+str(uuid.uuid4())+'.txt'
    report='/spool/'+name if service=='agent' else '/backups/'+name
    start=time.perf_counter()
    output=command('exec','-T',service,'/usr/bin/time','-v','-o',report,*args)
    elapsed=time.perf_counter()-start
    code='from pathlib import Path; import sys; print(Path(sys.argv[1]).read_text())'
    text=command('exec','-T',service,'python3','-c',code,report)
    rss=int(next(line.split(':')[-1].strip() for line in text.splitlines() if 'Maximum resident set size' in line))
    return output,elapsed,rss


def run(host_free_bytes,reuse=False,ephemeral_recovery=False,resume=False):
    output_path=ROOT/'.lab/phase2/performance-docker.json'
    results=[]
    if resume and output_path.exists():
        previous=json.loads(output_path.read_text())
        checkpoint=ROOT/'.lab/phase21'/('performance-checkpoint-'+str(uuid.uuid4())+'.json')
        checkpoint.write_text(json.dumps(previous,indent=2))
        results=[row for row in previous['results'] if row['status']=='PASS']
    for mib,rows in ((10,1024),(100,2048),(500,8192),(1024,16384)):
        size=mib*1024**2
        if any(row['original_bytes']==size for row in results):
            print(json.dumps({'mib':mib,'state':'previous_current_phase_pass_preserved'}),flush=True)
            continue
        estimate=size*(2 if reuse else 4)+512*1024**2
        if host_free_bytes < estimate+3*1024**3:
            results.append({'status':'BLOCKED','original_bytes':size,'reason':'backing-volume safety reserve'})
            continue
        fixture={'reused_read_only':True} if reuse else json.loads(command('run','--rm','--no-deps','seed','python3','scripts/performance_fixture.py','--mib',str(mib)))
        sql=f'CREATE TABLE IF NOT EXISTS demo.perf_{mib} (id INT PRIMARY KEY, payload VARBINARY(1024) NOT NULL) ENGINE=InnoDB; INSERT IGNORE INTO demo.perf_{mib} SELECT seq,RANDOM_BYTES(1024) FROM demo.seq_1_to_{rows};'
        command('exec','-T','source-db','mariadb','--defaults-file=/run/secrets/root_client','-e',sql)
        cfg=json.loads((ROOT/'.lab/agent/config.json').read_text())
        policy_arg=[]
        if reuse:
            cfg['source_root']='/performance-fixtures/'+str(size)+'/source'
            cfg['directories']=['public_html','private']
            policy=json.loads((ROOT/'.lab/agent/policy.json').read_text())
            policy['source_root']=cfg['source_root']
            policy_path=ROOT/'.lab/agent'/f'performance-{mib}-policy.json'
            policy_path.write_text(json.dumps(policy)); policy_path.chmod(0o600)
            policy_arg=['--policy','/config/'+policy_path.name]
        else:
            cfg['directories'].append('performance/'+str(mib))
        path=ROOT/'.lab/agent'/f'performance-{mib}.json'
        path.write_text(json.dumps(cfg)); path.chmod(0o600)
        backup,creation,ram1=timed('agent','backup',['agent/bin/backup-sentinel','backup','--config','/config/'+path.name]+policy_arg)
        sealed,encryption,ram2=timed('agent','seal',['agent/bin/sentinel-remote','seal','--backup',backup,'--config','/remote-config/client-docker.json'])
        text,transfer,ram3=timed('agent','transfer',['agent/bin/sentinel-remote','send','--sealed',sealed,'--config','/remote-config/client-docker.json'])
        receipt=json.loads(text)
        remote='/remote/complete/lab-agent/demo/'+receipt['object_id']
        target='/backups/performance-'+str(uuid.uuid4())
        _,decryption,ram4=timed('remote-recovery','decrypt',['agent/bin/sentinel-remote','recover','--sealed',remote,'--trust','/keys/trust-docker.json','--identity','/keys/identity-v1.agekey','--target',target])
        _,verification,ram5=timed('remote-recovery','verify',['agent/bin/backup-sentinel','verify','--backup',target])
        command('exec','-T','restore-db','mariadb','--defaults-file=/run/secrets/root_client','-e','DROP DATABASE IF EXISTS demo; CREATE DATABASE demo;')
        restored='/restore/performance-'+str(uuid.uuid4())
        recovery,restoration,ram6=timed('remote-recovery','restore',['agent/bin/backup-sentinel','restore','--backup',target,'--target',restored,'--config','/keys/config.json','--policy','/keys/policy.json'])
        recovery=json.loads(recovery)
        assert recovery['status']=='restored' and recovery['database_inventory']['foreign_keys_valid']
        assert recovery['database_inventory']['tables'][f'perf_{mib}']['rows']==rows
        desc=receipt['descriptor']
        code='from pathlib import Path; import sys,json; p=Path(sys.argv[1]); m=json.loads((p/"manifest.json").read_text()); print(json.dumps({"compressed_bytes":sum(a["size"] for a in m["artifacts"] if a["name"].endswith(".gz")),"backup_bytes":sum(f.stat().st_size for f in p.iterdir())}))'
        sizes=json.loads(command('exec','-T','agent','python3','-c',code,backup))
        results.append({'status':'PASS','scope':'actual source files + MariaDB export + encryption + TLS transfer + isolated files/SQL restore','original_bytes':size,'sql_fixture_rows':rows,'sql_fixture_payload_bytes':rows*1024,'compressed_bytes':sizes['compressed_bytes'],'encrypted_bytes':desc['payload_size'],'creation_seconds':creation,'encryption_seconds':encryption,'transfer_seconds':transfer,'decryption_seconds':decryption,'verification_seconds':verification,'restoration_seconds':restoration,'max_process_rss_kib':max(ram1,ram2,ram3,ram4,ram5,ram6),'memory_measurement':'GNU time high-water process RSS; not aggregate cgroup usage','temporary_accounting_bytes':size+2*sizes['backup_bytes']+2*desc['payload_size']+size,'temporary_measurement':'end-of-job source + local package + sealed + remote + decoded + recovered file bytes; excludes shared baseline fixtures','transfer_mib_per_second':desc['payload_size']/1024**2/transfer,'fixture':fixture,'remote_object_id':receipt['object_id'],'restoration':recovery})
        # Capture/ciphertext histories are permanent. Only this run's new derivative
        # recovery scratch may be released, after report/inventory validation.
        if ephemeral_recovery:
            cleanup='''from pathlib import Path
import json,shutil,sys,uuid
a,b=map(Path,sys.argv[1:]); assert a.parent==Path('/backups') and b.parent==Path('/restore')
assert a.name.startswith('performance-') and b.name.startswith('performance-')
uuid.UUID(a.name[12:]); uuid.UUID(b.name[12:])
assert not a.is_symlink() and not b.is_symlink()
m=json.loads((a/'manifest.json').read_text()); r=json.loads((b/'recovery-report.json').read_text())
assert r['status']=='restored' and r['files']['backup_id']==m['backup_id']
assert r['database_inventory']==m['database_inventory']
shutil.rmtree(a); shutil.rmtree(b)
'''
            command('exec','-T','remote-recovery','python3','-c',cleanup,target,restored)
            results[-1]['recovery_scratch_released_after_validation']=True
        host_free_bytes-=sizes['backup_bytes']+2*desc['payload_size'] if ephemeral_recovery else results[-1]['temporary_accounting_bytes']
        (ROOT/'.lab/phase2/performance-docker.json').write_text(json.dumps({'executed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sql_recovery_benchmarked':len(results)==4 and all(r['status']=='PASS' for r in results),'results':results},indent=2))
        print(json.dumps({'mib':mib,'status':'PASS'}),flush=True)
    output={'executed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sql_recovery_benchmarked':all(r['status']=='PASS' for r in results),'results':results}
    (ROOT/'.lab/phase2/performance-docker.json').write_text(json.dumps(output,indent=2))


if __name__=='__main__':
    if (ROOT/'.lab/phase21/RESOURCE-HOLD').exists():
        raise SystemExit('Benchmark paused after reported computer shutdowns: RESOURCE-HOLD active.')
    parser=argparse.ArgumentParser(); parser.add_argument('--host-free-bytes',type=int,required=True)
    parser.add_argument('--reuse-retained-fixtures',action='store_true')
    parser.add_argument('--ephemeral-recovery',action='store_true')
    parser.add_argument('--resume',action='store_true')
    args=parser.parse_args()
    run(args.host_free_bytes,args.reuse_retained_fixtures,args.ephemeral_recovery,args.resume)

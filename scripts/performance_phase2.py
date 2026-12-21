#!/usr/bin/env python3
"""Bounded file/crypto/TLS benchmark; SQL timings are BLOCKED unless separately measured."""
import argparse
from contextlib import redirect_stdout
import datetime
import gzip
import io
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from types import SimpleNamespace
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tests'))
from test_phase2 import Server
from sentinel_core.durable import atomic_bytes
from sentinel_remote.client import config, send
from sentinel_remote.common import decode
from sentinel_remote.crypto import local_engine, recover, seal

os.umask(0o077)
os.environ['PATH']=str(ROOT/'.lab/tools/usr/bin')+':'+os.environ['PATH']


def disk_bytes(root):
    return sum(p.stat().st_size for p in root.rglob('*') if p.is_file() and not p.is_symlink())


def worker(size, directory, reused_source=None):
    directory=Path(directory); directory.mkdir(mode=0o700)
    source=Path(reused_source) if reused_source else directory/'source'
    if reused_source:
        assert source.resolve().is_relative_to(ROOT/'.lab/phase2/performance-runs') and source.is_dir()
    else:
        source.mkdir(mode=0o700)
        (source/'public_html').mkdir(mode=0o700)
        (source/'private').mkdir(mode=0o700)
    started=time.perf_counter()
    # Three different compression classes: 50% zeros, 25% repeated text, 25% random bytes.
    sizes=(size//2,size//4,size-size//2-size//4)
    for name,length,kind in (('public_html/zeros.bin',sizes[0],'zero'),('public_html/repeated.txt',sizes[1],'text'),('private/random.bin',sizes[2],'random')):
        if reused_source:
            assert (source/name).stat().st_size==length
            continue
        with (source/name).open('xb') as stream:
            for offset in range(0,length,1024*1024):
                n=min(1024*1024,length-offset)
                data=os.urandom(n) if kind=='random' else (b'\0'*n if kind=='zero' else (b'Backup Sentinel LAB fictional record\n'*(n//36+1))[:n])
                # Ensure exact byte counts even if the repeated-text pattern length changes.
                if len(data)<n:
                    data=(data*(n//len(data)+1))[:n]
                stream.write(data)
    generation=time.perf_counter()-started
    peak=[0]; stop=threading.Event()
    def sample():
        while not stop.wait(.1):
            peak[0]=max(peak[0],disk_bytes(directory)+(size if reused_source else 0))
    sampler=threading.Thread(target=sample,daemon=True); sampler.start()
    server=None
    try:
        backup=directory/'backup'; backup.mkdir(mode=0o700)
        start=time.perf_counter()
        with tarfile.open(backup/'files.tar.gz','w:gz') as archive:
            for name in ('public_html','private'):
                archive.add(source/name,arcname=name)
        with gzip.open(backup/'database.sql.gz','wb') as output:
            output.write(b'-- Synthetic SQL format fixture: SQL benchmark BLOCKED without Docker\nCREATE TABLE fictional(id INT);\n-- Dump completed on 2026-12-04\n')
        (backup/'execution.log').write_text('{"scope":"performance_file_fixture_only"}\n')
        temporary=directory/'temporary'; temporary.mkdir(mode=0o700)
        inventory=backup/'inventory.json'; inventory.write_text(json.dumps({'foreign_keys_valid':True,'tables':{},'metadata':{}}))
        tools=temporary/'tools.json'; tools.write_text(json.dumps({'benchmark':'files+age+cURL+TLS; SQL not measured'}))
        cfg=temporary/'config.json'; cfg.write_text(json.dumps({'agent_id':'lab-agent','system_id':'demo','directories':['public_html','private']}))
        local_engine().manifest(SimpleNamespace(config=cfg,path=backup,started=datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00','Z'),id=str(uuid.uuid4()),tools=tools))
        inventory.unlink()
        creation=time.perf_counter()-start
        spool=directory/'spool'; spool.mkdir(mode=0o700)
        settings=config(ROOT/'.lab/phase2/sender-a/client-host.json')|{'spool_root':str(spool),'chunk_size':8*1024*1024,'operation_timeout':120,'attempts':2}
        start=time.perf_counter(); sealed=seal(backup,settings); encryption=time.perf_counter()-start
        server=Server(directory)
        settings['endpoint']=f'https://127.0.0.1:{server.port}'
        start=time.perf_counter(); receipt=send(sealed,settings); transfer=time.perf_counter()-start
        remote=server.root/'complete/lab-agent/demo'/receipt['object_id']
        decoded_root=directory/'decoded'; decoded_root.mkdir(mode=0o700)
        decoded=decoded_root/'backup'
        start=time.perf_counter(); recover(remote,ROOT/'.lab/phase2/recovery/trust-host.json',ROOT/'.lab/phase2/recovery/identity-v1.agekey',decoded); decrypt=time.perf_counter()-start
        start=time.perf_counter(); local_engine().verify(decoded); verification=time.perf_counter()-start
        restore_root=directory/'restored'; restore_root.mkdir(mode=0o700)
        options=temporary/'restore.cnf'; options.write_text('[client]\nhost=restore-db\nuser=fictional\npassword=fictional-only\nprotocol=tcp\n')
        policy=temporary/'policy.json'; policy.write_text(json.dumps({'source_root':str(source),'backup_root':str(decoded_root),'restore_root':str(restore_root),'source_db_host':'source-db','restore_db_host':'restore-db'}))
        cfg.write_text(json.dumps({'system_id':'demo','agent_id':'lab-agent','source_root':str(source),'directories':['public_html','private'],'excludes':[],'backup_root':str(decoded_root),'database':'demo','db_options':'/absent-source-options.cnf','restore_database':'demo','restore_options':str(options)}))
        start=time.perf_counter()
        with redirect_stdout(io.StringIO()):
            local_engine().extract(SimpleNamespace(path=decoded,target=str(restore_root/'files'),config=cfg,policy=policy))
        restoration=time.perf_counter()-start
        from sentinel_remote.common import file_hash
        for p in source.rglob('*'):
            if p.is_file():
                assert file_hash(p)==file_hash(restore_root/'files'/p.relative_to(source))
        desc=decode((sealed/'transfer.json').read_bytes())
        server.stop()
        peak[0]=max(peak[0],disk_bytes(directory)+(size if reused_source else 0))
        import importlib.metadata
        return {'status':'PASS','scope':'actual file archive + age + authenticated HTTPS/cURL + file restoration; SQL not benchmarked','original_bytes':size,'compressed_bytes':(backup/'files.tar.gz').stat().st_size+(backup/'database.sql.gz').stat().st_size,'encrypted_bytes':desc['payload_size'],'generation_seconds':generation,'source_reused_read_only':bool(reused_source),'creation_seconds':creation,'encryption_seconds':encryption,'transfer_seconds':transfer,'verification_seconds':verification,'decryption_seconds':decrypt,'restoration_seconds':restoration,'max_process_rss_kib':max(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss),'memory_measurement':'largest process high-water RSS (getrusage), not aggregate cgroup memory','peak_working_disk_bytes':peak[0],'disk_measurement':'all source+backup+spool+remote+decoded+restored bytes in this case, sampled at 100ms plus final sample','transfer_mib_per_second':desc['payload_size']/1024**2/transfer,'remote_object_id':receipt['object_id'],'source_retained':str(source),'recovery_directory':str(restore_root/'files'),'cryptography_version':importlib.metadata.version('cryptography')}
    finally:
        stop.set(); sampler.join(timeout=5)
        if server:
            server.stop()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--worker',type=int)
    parser.add_argument('--directory')
    parser.add_argument('--reuse-source')
    parser.add_argument('--reuse-run')
    parser.add_argument('--host-free-bytes',type=int,default=0,help='Actual Windows backing-volume free bytes; required safety gate on WSL')
    args=parser.parse_args()
    if args.worker:
        result=worker(args.worker,args.directory,args.reuse_source)
        atomic_bytes(Path(args.directory)/'result.json',json.dumps(result,indent=2).encode())
        return
    root=ROOT/'.lab/phase2/performance-runs'/str(uuid.uuid4()); root.mkdir(parents=True,mode=0o700)
    results=[]
    for size in (10*1024**2,100*1024**2,500*1024**2,1024**3):
        used=disk_bytes(root)
        # Conservative estimate plus hard safety reserve; never try to fill a real disk.
        needed=size*(3 if args.reuse_run else 4)+512*1024**2
        if args.host_free_bytes < used+needed+3*1024**3 or shutil.disk_usage(root).free < needed+3*1024**3 or used+needed>8*1024**3:
            results.append({'status':'BLOCKED','original_bytes':size,'reason':'conservative backing-volume/disk budget safety gate'})
            continue
        directory=root/str(size)
        start=time.perf_counter()
        arguments=[sys.executable,__file__,'--worker',str(size),'--directory',str(directory)]
        if args.reuse_run:
            arguments+=['--reuse-source',str(Path(args.reuse_run)/str(size)/'source')]
        proc=subprocess.run(arguments,check=False,capture_output=True,timeout=1800)
        if proc.returncode:
            result={'status':'FAIL','original_bytes':size,'reason':proc.stderr.decode()[-2000:]}
        else:
            result=json.loads((directory/'result.json').read_text())
        result['worker_wall_seconds']=time.perf_counter()-start
        results.append(result)
        print(json.dumps(result),flush=True)
    data={'executed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'results':results,'sql_recovery_benchmarked':False,'host_free_bytes_at_start':args.host_free_bytes,'run_directory':str(root),'note':'No production data or external server. Sources/history retained. Full SQL/Docker performance remains BLOCKED.'}
    atomic_bytes(ROOT/'.lab/phase2/performance.json',json.dumps(data,indent=2).encode())


if __name__=='__main__':
    if (ROOT/'.lab/phase21/RESOURCE-HOLD').exists():
        raise SystemExit('Benchmark paused after reported computer shutdowns: RESOURCE-HOLD active.')
    main()

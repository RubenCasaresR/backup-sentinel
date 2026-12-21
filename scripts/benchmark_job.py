#!/usr/bin/env python3
"""Supervise a project-scoped benchmark across UI/tool interruptions; persist real exit."""
import argparse
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
LAB=ROOT/'.lab/phase21'
STATE=LAB/'benchmark-job.json'


def save(data):
    temp=LAB/'.benchmark-state.tmp'
    temp.write_text(json.dumps(data,indent=2))
    os.replace(temp,STATE)


def alive(pid):
    if type(pid) is not int:
        return False
    try:
        os.kill(pid,0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=('start','supervise','status'))
    parser.add_argument('--host-free-bytes',type=int,default=0)
    args=parser.parse_args()
    if args.command in ('start','supervise') and (LAB/'RESOURCE-HOLD').exists():
        raise SystemExit('Benchmark paused: RESOURCE-HOLD is active after reported computer shutdowns.')
    if args.command=='status':
        state=json.loads(STATE.read_text()) if STATE.exists() else {'state':'not_started'}
        if state.get('state')=='running' and not alive(state.get('supervisor_pid')):
            state['state']='stale'
            state['note']='supervisor process is not running; likely interrupted by host shutdown'
        report=ROOT/'.lab/phase2/performance-docker.json'
        if report.exists():
            state['cases']=[{'mib':r['original_bytes']//1024**2,'status':r['status']} for r in json.loads(report.read_text())['results']]
        print(json.dumps(state))
        return
    if args.command=='start':
        if STATE.exists():
            previous=json.loads(STATE.read_text())
            if previous.get('state')=='running' and alive(previous.get('supervisor_pid')):
                raise SystemExit('A project benchmark is already running')
        with (LAB/'benchmark-supervisor.log').open('ab') as log:
            process=subprocess.Popen([sys.executable,__file__,'supervise','--host-free-bytes',str(args.host_free_bytes)],cwd=ROOT,stdout=log,stderr=log,start_new_session=True)
        print(json.dumps({'supervisor_pid':process.pid,'state':'started'}))
        return
    start=time.monotonic()
    save({'state':'running','supervisor_pid':os.getpid(),'started_at':datetime.datetime.now(datetime.timezone.utc).isoformat()})
    with (LAB/'benchmark-output.log').open('ab') as log:
        process=subprocess.Popen([sys.executable,str(ROOT/'scripts/performance_docker.py'),'--host-free-bytes',str(args.host_free_bytes),'--reuse-retained-fixtures','--ephemeral-recovery','--resume'],cwd=ROOT,stdout=log,stderr=log)
        code=process.wait()
    save({'state':'finished' if code==0 else 'failed','supervisor_pid':os.getpid(),'returncode':code,'elapsed_seconds':time.monotonic()-start,'finished_at':datetime.datetime.now(datetime.timezone.utc).isoformat()})


if __name__=='__main__':
    main()

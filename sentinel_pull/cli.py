"""Local-first CLI. Remote cleanup is deliberately not implemented."""
import argparse
import json
import os
from pathlib import Path
import signal
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def interrupted(signum,frame):
    raise InterruptedError('interrupted')


def main():
    os.umask(0o077)
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):
        signal.signal(sig,interrupted)
    p=argparse.ArgumentParser(description='Backup Sentinel local-first; TLS required, no remote deletion')
    p.add_argument('command',choices=('capture','once','loop','init-local','verify-local','verify-ack','cleanup'))
    for name in ('config','object','ack','signature'):
        p.add_argument('--'+name)
    args=p.parse_args()
    if args.command=='cleanup':
        raise ValueError('remote cleanup disabled')
    if args.command in ('capture','verify-ack'):
        from sentinel_pull.publisher import create, load_config, verify_ack
        c=load_config(args.config)
        result=create(c) if args.command=='capture' else verify_ack(c,args.object,args.ack,args.signature)
    else:
        from sentinel_pull.worker import DownloadWorker, settings
        from sentinel_pull.repository import initialize
        c=settings(args.config)
        if args.command=='init-local':
            initialize(c['repository']['root'],c['repository']['volume'])
            result={'state':'initialized'}
        else:
            worker=DownloadWorker(c)
            if args.command=='loop':
                while True:
                    print(json.dumps(worker.once()),flush=True)
                    time.sleep(30)
            elif args.command=='verify-local':
                checked=0
                with worker.repository.db() as db:
                    rows=[dict(row) for row in db.execute("SELECT * FROM jobs WHERE state='verified'")]
                for row in rows:
                    worker.validate_local(worker.repository.root/row['path'],row)
                    checked+=1
                result={'state':'verified','objects':checked}
            else:
                result=worker.once()
                print(json.dumps(result))
                return 1 if result['failures'] else 0
    print(json.dumps(result))
    return 0


if __name__=='__main__':
    try:
        raise SystemExit(main())
    except InterruptedError:
        print('{"state":"incomplete","error":"interrupted"}',file=sys.stderr)
        raise SystemExit(143)
    except Exception:
        print('{"state":"failed","error":"local_operation_rejected"}',file=sys.stderr)
        raise SystemExit(50)

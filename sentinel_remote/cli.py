"""Remote CLI; source production data is never deleted."""
import argparse
import json
import os
from pathlib import Path
import signal
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sentinel_remote.client import CurlClient, config, send
from sentinel_remote.common import decode, private_file
from sentinel_remote.crypto import recover, seal


def interrupted(signum, frame):
    raise InterruptedError('interrupted')


def main():
    os.umask(0o077)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, interrupted)
    parser = argparse.ArgumentParser(description='Encrypted authenticated remote backup engine; no plaintext fallback.')
    parser.add_argument('command', choices=['seal', 'send', 'status', 'cancel', 'recover'])
    for name in ('config', 'backup', 'sealed', 'target', 'trust', 'identity'):
        parser.add_argument('--' + name)
    args = parser.parse_args()
    if args.command == 'recover':
        print(json.dumps(recover(args.sealed, args.trust, args.identity, args.target)))
        return
    settings = config(args.config)
    if args.command == 'seal':
        print(seal(args.backup, settings))
    elif args.command == 'send':
        print(json.dumps(send(args.sealed, settings)))
    else:
        state = decode(private_file(Path(args.sealed) / 'state.json').read_bytes())
        from sentinel_remote.common import object_id
        sid = object_id(state['session_id'])
        print(json.dumps(CurlClient(settings).request('DELETE' if args.command == 'cancel' else 'GET', '/v1/transfers/' + sid)))


if __name__ == '__main__':
    try:
        main()
    except InterruptedError:
        print('{"state":"incomplete","error":"interrupted"}', file=sys.stderr)
        sys.exit(143)
    except Exception:
        print('{"state":"failed","error":"remote_operation_rejected"}', file=sys.stderr)
        sys.exit(50)

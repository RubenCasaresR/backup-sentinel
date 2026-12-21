"""Explicit FTPS lab server: mandatory TLS on control and data; read-only user jails."""
import argparse
import hashlib
import hmac
import json
import logging
from pathlib import Path
import time

from OpenSSL import SSL
from pyftpdlib.authorizers import AuthenticationFailed, DummyAuthorizer
from pyftpdlib.handlers import TLS_DTPHandler, TLS_FTPHandler
from pyftpdlib.servers import FTPServer


def serve(config_path):
    config_path=Path(config_path)
    config=json.loads(config_path.read_text())
    class Accounts(DummyAuthorizer):
        def validate_authentication(self,username,password,handler):
            current=json.loads(config_path.read_text())
            record=current['accounts'].get(username)
            if not record or not record['enabled']:
                raise AuthenticationFailed('Authentication failed')
            actual=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(record['salt']),600000).hex()
            if not hmac.compare_digest(actual,record['password_hash']):
                raise AuthenticationFailed('Authentication failed')
    authorizer=Accounts()
    for username,record in config['accounts'].items():
        authorizer.add_user(username,'not-used',record['home'],perm='elr')
    class LabTLSData(TLS_DTPHandler):
        def send(self,data):
            delay=config.get('data_delay_seconds',0)
            if delay:
                time.sleep(delay)
            return super().send(data)
    class Handler(TLS_FTPHandler):
        dtp_handler=LabTLSData
        tls_control_required=True
        tls_data_required=True
        permit_foreign_addresses=False
        permit_privileged_ports=False
        auth_failed_timeout=0
        timeout=30
        def ftp_REST(self,line):
            # A lab server capability setting, not a TLS/security bypass.
            current=json.loads(config_path.read_text())
            if not current.get('rest_supported',True):
                print('{"event":"rest_not_supported"}',flush=True)
                self.respond('502 REST unavailable')
                return
            print(json.dumps({'event':'rest','offset':line if line.isdigit() else 'invalid'}),flush=True)
            return super().ftp_REST(line)
    Handler.authorizer=authorizer
    Handler.certfile=config['certfile']
    Handler.keyfile=config['keyfile']
    context=SSL.Context(SSL.TLS_SERVER_METHOD)
    context.set_min_proto_version(SSL.TLS1_2_VERSION)
    context.use_certificate_file(config['certfile'])
    context.use_privatekey_file(config['keyfile'])
    context.check_privatekey()
    Handler.ssl_context=context
    Handler.passive_ports=range(config['passive_first'],config['passive_last']+1)
    Handler.banner='Backup Sentinel LAB FTPS'
    logging.basicConfig(level=logging.WARNING)
    server=FTPServer((config['host'],config['port']),Handler)
    server.max_cons=16
    server.max_cons_per_ip=8
    server.serve_forever(timeout=.2,blocking=True,handle_exit=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',required=True)
    serve(parser.parse_args().config)

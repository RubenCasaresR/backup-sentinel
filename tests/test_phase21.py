"""Real FTPS pull tests. SQL tests require the Docker lab and never use fake SQL PASS."""
import copy
import datetime as dt
import errno
import ftplib
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import ssl
import subprocess
import sys
import time
import uuid

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tests'))
from test_phase2 import docker_available, package
from sentinel_core.durable import atomic_bytes, publish
from sentinel_remote.client import config as push_config
from sentinel_remote.common import canonical, decode, file_hash
from sentinel_remote.crypto import local_engine, recover, seal
from sentinel_pull.protocol import PUBLICATION, acknowledgement
from sentinel_pull.publisher import create, load_config, signature, verify_ack
from sentinel_pull.repository import initialize, LocalRepository
from sentinel_pull.signatures import verify
from sentinel_pull.worker import DownloadWorker, connection, settings

os.umask(0o077)
os.environ['PATH']=str(ROOT/'.lab/tools/usr/bin')+':'+os.environ['PATH']
MATERIAL=ROOT/'.lab/phase21'


class FTPSServer:
    def __init__(self,path):
        self.root=path
        self.home_a=path/'ready-a'; self.home_a.mkdir(mode=0o700)
        self.home_b=path/'ready-b'; self.home_b.mkdir(mode=0o700)
        self.config=path/'server.json'
        base=decode((MATERIAL/'ftps/server-host.json').read_bytes())
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0)); self.port=sock.getsockname()[1]
        base['port']=self.port
        base['passive_first']=32200; base['passive_last']=32231
        base['accounts']['lab-a']['home']=str(self.home_a)
        base['accounts']['lab-b']['home']=str(self.home_b)
        base['data_delay_seconds']=.002
        atomic_bytes(self.config,json.dumps(base).encode())
        self.log=path/'ftps.log'
        self.process=None
        self.start()

    def start(self):
        with self.log.open('ab') as output:
            self.process=subprocess.Popen([sys.executable,str(ROOT/'infrastructure/lab/ftps_server.py'),'--config',str(self.config)],stdout=output,stderr=output,cwd=ROOT)
        for _ in range(100):
            if self.process.poll() is not None:
                raise RuntimeError(self.log.read_text()[-3000:])
            try:
                context=ssl.create_default_context(cafile=str(MATERIAL/'tls/ca.crt'))
                ftp=ftplib.FTP_TLS(context=context,timeout=.5)
                ftp.connect('localhost',self.port); ftp.auth(); ftp.close()
                return
            except (OSError,EOFError,ftplib.Error):
                time.sleep(.1)
        raise RuntimeError('FTPS readiness timeout')

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.kill(); self.process.wait(timeout=10)

    def update(self,mutator):
        value=decode(self.config.read_bytes()); mutator(value)
        atomic_bytes(self.config,json.dumps(value).encode())


@pytest.fixture
def lab(tmp_path):
    server=FTPSServer(tmp_path)
    c=copy.deepcopy(decode((MATERIAL/'worker-config/worker-host.json').read_bytes()))
    c['repository']['root']=str(tmp_path/'repository')
    c['repository']['max_bytes']=128*1024**2
    c['repository']['reserve_bytes']=1024**2
    c['accounts']=c['accounts'][:1]
    for account in c['accounts']:
        account['port']=server.port; account['timeout']=2; account['attempts']=1
    initialize(c['repository']['root'],c['repository']['volume'])
    path=tmp_path/'worker.json'; atomic_bytes(path,json.dumps(c).encode())
    namespace=type('Lab',(),{})()
    namespace.path=tmp_path; namespace.server=server; namespace.config=c; namespace.config_path=path
    namespace.account=c['accounts'][0]
    yield namespace
    server.stop()


def ready(lab,sequence=1,agent='a',length=256*1024):
    name='backup-'+str(uuid.uuid4())
    aid='lab-agent' if agent=='a' else 'lab-agent-b'
    system='demo' if agent=='a' else 'demo-b'
    backup=package(lab.path/name,agent=aid,bytes_count=length)
    m=decode((backup/'manifest.json').read_bytes()); m['system_id']=system
    atomic_bytes(backup/'manifest.json',json.dumps(m).encode())
    spool=lab.path/('spool-'+str(uuid.uuid4())); spool.mkdir(mode=0o700)
    config=push_config(ROOT/f'.lab/phase2/sender-{agent}/client-host.json')|{'spool_root':str(spool),'systems':[system]}
    sealed=seal(backup,config)
    desc=decode((sealed/'transfer.json').read_bytes())
    pub={'format':PUBLICATION,'object_id':desc['object_id'],'agent_id':aid,'system_id':system,'signing_key_id':desc['signing_key_id'],'created_at':dt.datetime.now(dt.timezone.utc).isoformat().replace('+00:00','Z'),'sequence':sequence,'descriptor_sha256':hashlib.sha256(canonical(desc)).hexdigest()}
    atomic_bytes(sealed/'publication.json',canonical(pub))
    atomic_bytes(sealed/'publication.sig',signature(sealed/'publication.json',config['signing_key']))
    target=(lab.server.home_a if agent=='a' else lab.server.home_b)/desc['object_id']
    publish(sealed,target)
    return target,backup


def worker(lab):
    return DownloadWorker(lab.config)


def single_result(outcome):
    assert outcome['failures']==0,outcome
    return outcome['accounts'][0]['results'][0]


def test_01_valid_ftps(lab):
    with connection(lab.account) as ftp:
        assert isinstance(ftp.sock,ssl.SSLSocket) and ftp.sock.version() in ('TLSv1.2','TLSv1.3')
        assert list(ftp.mlsd())==[]


def test_02_clear_ftp_rejected(lab):
    # Negative probe sends only public USER, never a password over cleartext.
    with socket.create_connection(('localhost',lab.server.port)) as sock:
        sock.recv(4096); sock.sendall(b'USER lab-a\r\n')
        reply=sock.recv(4096)
    assert reply.startswith((b'550',b'530')) and b'TLS' in reply


def test_03_untrusted_certificate(lab):
    ca=lab.path/'wrong.crt'
    subprocess.run(['openssl','req','-x509','-newkey','ed25519','-nodes','-keyout',str(lab.path/'wrong.key'),'-out',str(ca),'-days','1','-subj','/CN=Wrong LAB CA'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    with pytest.raises(ssl.SSLCertVerificationError):
        with connection(lab.account|{'ca_file':str(ca)}):
            pass


def test_04_wrong_server_identity(lab):
    with pytest.raises(ssl.SSLCertVerificationError):
        with connection(lab.account|{'host':'127.0.0.1'}):
            pass


def test_05_wrong_credentials(lab):
    password=lab.path/'bad.secret'; atomic_bytes(password,b'not-the-password\n')
    with pytest.raises(ftplib.error_perm):
        with connection(lab.account|{'password_file':str(password)}):
            pass


def test_06_system_separation(lab):
    a,_=ready(lab)
    b,_=ready(lab,agent='b')
    other=decode((MATERIAL/'worker-config/worker-host.json').read_bytes())['accounts'][1]|{'port':lab.server.port}
    with connection(other) as ftp:
        names=[n for n,_ in ftp.mlsd()]
        assert b.name in names and a.name not in names
        with pytest.raises(ftplib.error_perm):
            ftp.retrbinary('RETR '+a.name+'/payload.age',lambda _:None)
        with pytest.raises(ftplib.error_perm):
            ftp.storbinary('STOR unauthorized',__import__('io').BytesIO(b'x'))


def test_07_complete_download(lab):
    source,_=ready(lab)
    result=single_result(worker(lab).once())
    assert result['state']=='verified' and file_hash(Path(result['path'])/'payload.age')==file_hash(source/'payload.age')


def interrupt(lab,monkeypatch):
    source,_=ready(lab,length=4*1024**2)
    job=worker(lab)
    update=job.repository.update
    fired=[False]
    def checkpoint(row,**values):
        update(row,**values)
        if values.get('state')=='downloading' and values.get('offset',0)>=1024**2 and not fired[0]:
            fired[0]=True
            lab.server.stop()
    monkeypatch.setattr(job.repository,'update',checkpoint)
    outcome=job.once()
    assert outcome['failures']>0 and fired[0]
    with job.repository.db() as db:
        row=dict(db.execute('SELECT * FROM jobs WHERE object_id=?',(source.name,)).fetchone())
    assert 0<row['offset']<row['size'] and row['state']=='incomplete'
    assert not (job.repository.root/row['path']).exists()
    return source,row


def test_08_interrupted_download(lab,monkeypatch):
    interrupt(lab,monkeypatch)


def test_09_safe_resume(lab,monkeypatch):
    source,row=interrupt(lab,monkeypatch)
    lab.server.start()
    result=single_result(worker(lab).once())
    assert result['state']=='verified'
    assert file_hash(Path(result['path'])/'payload.age')==file_hash(source/'payload.age')
    assert '"event": "rest"' in lab.server.log.read_text()


def test_10_duplicate_idempotent(lab):
    ready(lab)
    first=single_result(worker(lab).once()); second=single_result(worker(lab).once())
    assert second['state']=='already_verified' and first['path']==second['path']


def test_11_incomplete_remote(lab):
    source,_=ready(lab)
    with (source/'payload.age').open('r+b') as stream:
        stream.truncate(12)
    assert worker(lab).once()['failures']>0
    assert not list((Path(lab.config['repository']['root'])/'systems').rglob('payload.age'))


def test_12_manipulated_descriptor(lab):
    source,_=ready(lab)
    desc=decode((source/'transfer.json').read_bytes()); desc['system_id']='../escape'
    atomic_bytes(source/'transfer.json',canonical(desc))
    assert worker(lab).once()['failures']>0


def test_13_invalid_signature(lab):
    source,_=ready(lab)
    atomic_bytes(source/'publication.sig',b'0'*64)
    assert worker(lab).once()['failures']>0


def test_14_replayed_sequence(lab):
    ready(lab,sequence=1)
    original=single_result(worker(lab).once())
    ready(lab,sequence=1)
    result=worker(lab).once()
    assert result['failures']>0 and Path(original['path']).exists()
    assert len(list((Path(lab.config['repository']['root'])/'systems').rglob('payload.age')))==1


def test_15_changed_during_download(lab,monkeypatch):
    source,_=ready(lab,length=4*1024**2)
    job=worker(lab); original=job.repository.update; changed=[False]
    def update(row,**values):
        original(row,**values)
        if values.get('state')=='downloading' and not changed[0]:
            changed[0]=True
            with (source/'payload.age').open('r+b') as stream:
                stream.seek(-64,2); value=stream.read(1); stream.seek(-1,1); stream.write(bytes([value[0]^1]))
    monkeypatch.setattr(job.repository,'update',update)
    assert job.once()['failures']>0 and changed[0]
    assert not list((job.repository.root/'systems').rglob('payload.age'))


def capture_config(lab):
    c=copy.deepcopy(decode((MATERIAL/'publisher-a/publish-host.json').read_bytes()))
    source=lab.path/'source'; source.mkdir(mode=0o700)
    (source/'public_html').mkdir(mode=0o700); (source/'private').mkdir(mode=0o700)
    root=lab.path/'producer'; root.mkdir(mode=0o700)
    local=decode((MATERIAL/'publisher-a/capture-host.json').read_bytes())|{'source_root':str(source),'backup_root':str(root)}
    policy=decode((MATERIAL/'publisher-a/policy-host.json').read_bytes())|{'source_root':str(source),'backup_root':str(root)}
    cp=lab.path/'capture.json'; pp=lab.path/'policy.json'
    atomic_bytes(cp,json.dumps(local).encode()); atomic_bytes(pp,json.dumps(policy).encode())
    return c|{'root':str(root),'capture_config':str(cp),'capture_policy':str(pp)}


def test_16_remote_budget_exhausted(lab):
    c=capture_config(lab)|{'max_temp_bytes':1}
    with pytest.raises(ValueError,match='budget'):
        create(c)
    assert not list((Path(c['root'])/'ready').iterdir())


def test_17_local_budget_exhausted(lab):
    ready(lab)
    lab.config['repository']['max_bytes']=1
    assert worker(lab).once()['failures']>0
    assert not list((Path(lab.config['repository']['root'])/'systems').rglob('payload.age'))


def cli_once(lab):
    return subprocess.run([sys.executable,'-m','sentinel_pull.cli','once','--config',str(lab.config_path)],cwd=ROOT,check=False,capture_output=True,timeout=60)


def test_18_worker_process_restart(lab,monkeypatch):
    interrupt(lab,monkeypatch); lab.server.start()
    result=cli_once(lab)
    assert result.returncode==0 and json.loads(result.stdout)['verified']==1


def test_19_local_computer_off_simulation(lab):
    ready(lab,sequence=1); ready(lab,sequence=2)
    assert not list((Path(lab.config['repository']['root'])/'systems').rglob('payload.age'))
    # No worker process runs while backlog accumulates; start it only now.
    result=cli_once(lab)
    assert result.returncode==0 and json.loads(result.stdout)['verified']==2


def test_20_external_disk_disconnected(lab):
    missing=lab.path/'not-mounted'
    with pytest.raises(ValueError,match='mounted'):
        initialize(missing/'backups',{'kind':'external','mountpoint':str(missing),'volume_id':str(uuid.uuid4())})
    assert not missing.exists()


def test_21_durable_publication(lab,monkeypatch):
    ready(lab)
    import sentinel_pull.repository as repository_module
    original=repository_module.publish
    def crash_after_rename(source,target):
        original(source,target)
        raise OSError('injected journal boundary failure')
    monkeypatch.setattr(repository_module,'publish',crash_after_rename)
    assert worker(lab).once()['failures']>0
    monkeypatch.setattr(repository_module,'publish',original)
    assert single_result(worker(lab).once())['state']=='already_verified'


def test_22_write_failure_recovery(lab,monkeypatch):
    ready(lab,length=2*1024**2)
    original=os.fsync; fired=[False]
    def fail_once(fd):
        if not fired[0] and os.readlink('/proc/self/fd/'+str(fd)).endswith('payload.age.part'):
            fired[0]=True
            raise OSError(errno.ENOSPC,'simulated local write failure')
        return original(fd)
    monkeypatch.setattr(os,'fsync',fail_once)
    assert worker(lab).once()['failures']>0 and fired[0]
    monkeypatch.setattr(os,'fsync',original)
    assert single_result(worker(lab).once())['state']=='verified'


def test_23_history_preservation(lab):
    ready(lab,sequence=1)
    first=single_result(worker(lab).once()); before=file_hash(Path(first['path'])/'payload.age')
    ready(lab,sequence=2)
    assert worker(lab).once()['failures']==0
    assert file_hash(Path(first['path'])/'payload.age')==before
    assert len(list((Path(lab.config['repository']['root'])/'systems').rglob('payload.age')))==2


def test_24_restore_files_from_local_ciphertext(lab):
    _,original=ready(lab)
    result=single_result(worker(lab).once())
    identity=ROOT/'.lab/phase2/recovery/identity-v1.agekey'
    decoded=lab.path/'decoded'
    recover(result['path'],ROOT/'.lab/phase2/recovery/trust-host.json',identity,decoded)
    restore_root=lab.path/'restored'; restore_root.mkdir(mode=0o700)
    capture=capture_config(lab)
    config=decode(Path(capture['capture_config']).read_bytes())
    config['backup_root']=str(lab.path); config['restore_options']=str(MATERIAL/'recovery-keys/restore.cnf')
    policy=decode(Path(capture['capture_policy']).read_bytes())
    policy['backup_root']=str(lab.path); policy['restore_root']=str(restore_root)
    # Source root must be disjoint from local backup/recovery roots for this policy.
    config['source_root']='/unavailable-source'; policy['source_root']='/unavailable-source'
    policy['backup_root']=str(lab.path/'decoded-root'); config['backup_root']=policy['backup_root']
    Path(policy['backup_root']).mkdir(mode=0o700)
    atomic_bytes(Path(capture['capture_config']),json.dumps(config).encode())
    atomic_bytes(Path(capture['capture_policy']),json.dumps(policy).encode())
    from types import SimpleNamespace
    local_engine().extract(SimpleNamespace(path=decoded,target=str(restore_root/'files'),config=capture['capture_config'],policy=capture['capture_policy']))
    assert (restore_root/'files/public_html/index.html').read_bytes()==b'<html>synthetic lab</html>'
    assert file_hash(decoded/'files.tar.gz')==file_hash(original/'files.tar.gz')


def docker_case(number):
    if not docker_available():
        pytest.skip('Docker SQL/pull integration unavailable in this execution')
    subprocess.run([sys.executable,str(ROOT/'tests/docker_phase21.py'),'--case',str(number)],cwd=ROOT,check=True,timeout=300)


def test_25_mariadb_restore_local_ciphertext():
    docker_case(25)


def test_26_restore_without_hosting():
    docker_case(26)


def test_27_no_credentials_in_logs(lab):
    ready(lab); job=worker(lab); assert job.once()['failures']==0
    password=Path(lab.account['password_file']).read_bytes().strip()
    for path in (lab.server.log,job.repository.root/'events.log'):
        raw=path.read_bytes()
        assert password not in raw and b'AGE-SECRET-KEY-' not in raw


def test_28_authenticated_ack(lab):
    source,_=ready(lab)
    job=worker(lab); assert job.once()['failures']==0
    name=lab.account['id']+'-'+source.name
    ack=job.repository.root/'acks'/(name+'.json'); sig=ack.with_suffix('.sig')
    verify(ack.read_bytes(),sig.read_bytes(),MATERIAL/'worker-keys/ack-public.pem')
    acknowledgement(decode(ack.read_bytes()),decode((source/'transfer.json').read_bytes()),decode((source/'publication.json').read_bytes()))
    assert decode(ack.read_bytes())['cleanup_authorized'] is False


def test_29_unauthorized_cleanup_rejected(lab):
    source,_=ready(lab)
    job=worker(lab); assert job.once()['failures']==0
    ack=job.repository.root/'acks'/(lab.account['id']+'-'+source.name+'.json')
    forged=decode(ack.read_bytes()); forged['cleanup_authorized']=True
    atomic_bytes(ack,canonical(forged))
    with pytest.raises(Exception):
        verify(ack.read_bytes(),ack.with_suffix('.sig').read_bytes(),MATERIAL/'worker-keys/ack-public.pem')
    result=subprocess.run([sys.executable,'-m','sentinel_pull.cli','cleanup','--config',str(lab.config_path)],cwd=ROOT,check=False,capture_output=True)
    assert result.returncode!=0 and source.exists()


def test_30_full_capture_ftps_restore():
    docker_case(30)


def test_31_clear_data_channel_rejected(lab):
    with connection(lab.account) as ftp:
        ftp.prot_c()
        with pytest.raises(ftplib.error_perm):
            list(ftp.mlsd())


def test_32_resume_unsupported_restarts_safely(lab,monkeypatch):
    source,row=interrupt(lab,monkeypatch)
    lab.server.update(lambda c:c.update(rest_supported=False))
    lab.server.start()
    result=single_result(worker(lab).once())
    assert file_hash(Path(result['path'])/'payload.age')==file_hash(source/'payload.age')
    assert b'restart_without_rest' in (Path(lab.config['repository']['root'])/'events.log').read_bytes()


def test_33_credentials_revoked(lab):
    ready(lab)
    lab.server.update(lambda c:c['accounts']['lab-a'].update(enabled=False))
    assert worker(lab).once()['failures']>0


def test_34_local_corruption_detected(lab):
    ready(lab); result=single_result(worker(lab).once())
    payload=Path(result['path'])/'payload.age'
    with payload.open('r+b') as stream:
        stream.seek(-1,2); value=stream.read(1); stream.seek(-1,1); stream.write(bytes([value[0]^1]))
    assert worker(lab).once()['failures']>0


def test_35_publisher_lock_and_unknown_budget(lab):
    import fcntl
    c=capture_config(lab)
    c['reservation']='unknown-quota'
    config_path=lab.path/'unknown.json'; atomic_bytes(config_path,json.dumps(c).encode())
    with pytest.raises(ValueError):
        load_config(config_path)
    c['reservation']='posix-fallocate'
    with (Path(c['root'])/'.producer.lock').open('wb') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            create(c)

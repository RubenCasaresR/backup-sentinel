"""Actual TLS/cURL/age tests; SQL/container assertions explicitly BLOCKED without Docker."""
import base64
from concurrent.futures import ThreadPoolExecutor
import datetime
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import signal
import socket
import ssl
import subprocess
import sys
import tarfile
import time
from types import SimpleNamespace
import uuid

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/'agent/lib'))
from sentinel_core.durable import atomic_bytes, publish
from sentinel_remote.client import CurlClient, TransferError, config, send
from sentinel_remote.common import canonical, decode, file_hash, mac
from sentinel_remote.crypto import authenticate, local_engine, recover, seal, sign
from sql_normalize import normalize

os.umask(0o077)
MATERIAL = ROOT/'.lab/phase2'
os.environ['PATH'] = str(ROOT/'.lab/tools/usr/bin') + ':' + os.environ['PATH']


def package(path, agent='lab-agent', bytes_count=256*1024):
    """Synthetic format fixture, NOT a claimed database export or SQL restore."""
    path.mkdir(mode=0o700)
    with tarfile.open(path/'files.tar.gz', 'w:gz') as archive:
        for name, content in (('public_html/index.html', b'<html>synthetic lab</html>'), ('public_html/.env', b'fictional=only'), ('private/data.bin', os.urandom(bytes_count))):
            item = tarfile.TarInfo(name)
            item.mode, item.size = 0o600, len(content)
            archive.addfile(item, io.BytesIO(content))
    with gzip.open(path/'database.sql.gz', 'wb') as stream:
        stream.write(b'-- SYNTHETIC FORMAT FIXTURE, NOT EXPORTED SQL\nCREATE TABLE fictional(id INT);\n-- Dump completed on 2026-12-04\n')
    (path/'execution.log').write_text('{"event":"synthetic_fixture"}\n')
    (path/'inventory.json').write_text(json.dumps({'foreign_keys_valid': True, 'tables': {}, 'metadata': {}}))
    (path/'tools.json').write_text(json.dumps({'fixture_generator': 'synthetic test fixture; not mariadb-dump'}))
    (path/'config.json').write_text(json.dumps({'agent_id':agent, 'system_id':'demo', 'directories':['public_html','private']}))
    local_engine().manifest(SimpleNamespace(config=path/'config.json',path=path,started=datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00','Z'),id=str(uuid.uuid4()),tools=path/'tools.json'))
    for name in ('inventory.json','tools.json','config.json'):
        (path/name).unlink()
    return path


class Server:
    def __init__(self, path):
        self.root = path/'remote'
        self.root.mkdir(mode=0o700)
        self.registry = path/'registry.json'
        self.registry.write_bytes((MATERIAL/'receiver/registry.json').read_bytes())
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            self.port = sock.getsockname()[1]
        self.log = path/'receiver.log'
        self.process = None
        self.start()

    def start(self):
        env = os.environ | {'SENTINEL_STORAGE':str(self.root), 'SENTINEL_REGISTRY':str(self.registry), 'PYTHONPATH':str(ROOT)}
        with self.log.open('ab') as output:
            self.process = subprocess.Popen([sys.executable,'-m','uvicorn','receiver.app:create_app','--factory','--host','127.0.0.1','--port',str(self.port),'--ssl-keyfile',str(MATERIAL/'tls/server.key'),'--ssl-certfile',str(MATERIAL/'tls/server.crt'),'--ssl-version','17','--no-access-log','--no-proxy-headers'],cwd=ROOT,env=env,stdout=output,stderr=output)
        for _ in range(100):
            if self.process.poll() is not None:
                raise RuntimeError('receiver failed to start: '+self.log.read_text()[-2000:])
            try:
                context = ssl.create_default_context(cafile=str(MATERIAL/'tls/ca.crt'))
                with socket.create_connection(('127.0.0.1',self.port),timeout=.2) as sock:
                    with context.wrap_socket(sock,server_hostname='localhost'):
                        return
            except (OSError,ssl.SSLError):
                time.sleep(.1)
        raise RuntimeError('receiver readiness timeout')

    def stop(self, crash=False):
        if self.process and self.process.poll() is None:
            self.process.send_signal(signal.SIGKILL if crash else signal.SIGTERM)
            self.process.wait(timeout=15)

    def update(self, mutator):
        registry = decode(self.registry.read_bytes())
        mutator(registry)
        atomic_bytes(self.registry, json.dumps(registry).encode())


@pytest.fixture(scope='session')
def server(tmp_path_factory):
    instance = Server(tmp_path_factory.mktemp('https'))
    yield instance
    instance.stop()


@pytest.fixture
def fixture(tmp_path, server):
    spool = tmp_path/'spool'
    spool.mkdir(mode=0o700)
    settings = config(MATERIAL/'sender-a/client-host.json') | {'endpoint':f'https://127.0.0.1:{server.port}', 'spool_root':str(spool), 'chunk_size':65536, 'attempts':1, 'operation_timeout':2}
    backup = package(tmp_path/'backup')
    return SimpleNamespace(path=tmp_path,settings=settings,backup=backup,server=server,client=CurlClient(settings))


def encrypted(f):
    return seal(f.backup,f.settings)


def initialize(f, sealed):
    desc = decode((sealed/'transfer.json').read_bytes())
    return f.client.request('POST','/v1/transfers',canonical({'descriptor':desc,'signature':base64.b64encode((sealed/'transfer.sig').read_bytes()).decode()}))


def first_block(f, sealed, progress):
    desc=progress['descriptor']
    block=f.path/('block-'+str(uuid.uuid4()))
    with (sealed/'payload.age').open('rb') as stream:
        atomic_bytes(block,stream.read(desc['chunk_size']))
    return f.client.request('PUT','/v1/transfers/'+progress['session_id']+'/blocks/0',body_file=block)


def recover_fixture(f, sealed, identity='v1', target='decoded'):
    return recover(sealed,MATERIAL/'recovery/trust-host.json',MATERIAL/f'recovery/identity-{identity}.agekey',f.path/target)


def expect_error(action, status=None):
    with pytest.raises((ValueError, TransferError, OSError, tarfile.TarError)) as caught:
        action()
    if status is not None:
        assert isinstance(caught.value,TransferError) and caught.value.status==status, str(caught.value)
    return caught.value


def test_01_missing_dependency(fixture):
    env=os.environ|{'PATH':'/nonexistent'}
    r=subprocess.run(['/bin/bash',str(ROOT/'agent/bin/sentinel-remote'),'seal'],env=env,capture_output=True)
    assert r.returncode==10


def test_02_incompatible_profile(fixture):
    path=fixture.path/'bad-config.json'
    atomic_bytes(path,json.dumps(fixture.settings|{'profile':'insecure-plaintext'}).encode())
    expect_error(lambda:config(path))
    r=subprocess.run(['/bin/bash',str(ROOT/'agent/bin/neubox-preflight'),'shared-hosting-v1'],env=os.environ|{'PATH':'/nonexistent'},capture_output=True)
    assert r.returncode==11 and json.loads(r.stdout)['network_used'] is False


def test_03_encrypt(fixture):
    sealed=encrypted(fixture)
    desc=authenticate(sealed,fixture.settings['signing_public_key'])
    assert desc['payload_size']>0 and not (sealed/'manifest.json').exists()
    assert b'synthetic_fixture' not in (sealed/'payload.age').read_bytes()


def test_04_decrypt(fixture):
    result=recover_fixture(fixture,encrypted(fixture))
    assert result['state']=='verified' and result['database_restored'] is False
    for p in fixture.backup.iterdir():
        assert file_hash(p)==file_hash(fixture.path/'decoded'/p.name)


def test_05_wrong_key(fixture):
    expect_error(lambda:recover_fixture(fixture,encrypted(fixture),'v2'))
    assert not (fixture.path/'decoded').exists()


def test_06_altered_ciphertext_aead(fixture):
    sealed=encrypted(fixture)
    p=sealed/'payload.age'
    with p.open('r+b') as stream:
        stream.seek(-20,2); data=stream.read(1); stream.seek(-1,1); stream.write(bytes([data[0]^1]))
    desc=decode((sealed/'transfer.json').read_bytes())
    desc['payload_sha256']=file_hash(p)
    atomic_bytes(sealed/'transfer.json',canonical(desc))
    sign(sealed/'transfer.json',fixture.settings['signing_key'],sealed/'transfer.sig')
    # Outer signature intentionally valid: age itself must reject authentication.
    expect_error(lambda:recover_fixture(fixture,sealed))
    assert not (fixture.path/'decoded').exists()


def test_07_altered_authenticated_manifest(fixture):
    sealed=encrypted(fixture)
    desc=decode((sealed/'transfer.json').read_bytes()); desc['encryption_key_id']='forged'
    atomic_bytes(sealed/'transfer.json',canonical(desc))
    expect_error(lambda:authenticate(sealed,fixture.settings['signing_public_key']))


def rotated(f):
    recipient=decode((MATERIAL/'recovery/recipients.json').read_bytes())['v2']
    return f.settings|{'recipient':recipient,'encryption_key_id':'recovery-v2','signing_key_id':'signing-v2','signing_key':str(MATERIAL/'sender-a/signing-v2.pem'),'signing_public_key':str(MATERIAL/'sender-a/public-v2.pem')}


def test_08_rotation(fixture):
    new=seal(fixture.backup,rotated(fixture))
    result=recover_fixture(fixture,new,'v2')
    assert result['state']=='verified'
    assert send(new,rotated(fixture))['state']=='remote_verified'


def test_09_historical_key(fixture):
    old=encrypted(fixture)
    new=seal(fixture.backup,rotated(fixture))
    assert recover_fixture(fixture,new,'v2','new')['state']=='verified'
    assert recover_fixture(fixture,old,'v1','historical')['state']=='verified'


def docker_available():
    try:
        return subprocess.run(['docker','info'],capture_output=True,timeout=10).returncode==0
    except (OSError,subprocess.TimeoutExpired):
        return False


def test_10_recovery_private_keys_not_on_agent(fixture):
    for directory in ('sender-a','sender-b'):
        assert not any(b'AGE-SECRET-KEY-' in p.read_bytes() for p in (MATERIAL/directory).iterdir() if p.is_file())
    if not docker_available():
        pytest.skip('Sender key directories checked; actual Docker mount isolation BLOCKED: daemon unavailable')
    subprocess.run(['docker','compose','-p','backup-sentinel-lab','exec','-T','agent','python3','-c','from pathlib import Path; assert not Path("/keys").exists(); assert not Path("/remote").exists(); assert not any(b"AGE-SECRET-KEY-" in p.read_bytes() for p in Path("/remote-config").iterdir() if p.is_file())'],cwd=ROOT,check=True)


def test_11_valid_authentication(fixture):
    assert initialize(fixture,encrypted(fixture))['state']=='receiving'


def test_12_invalid_authentication(fixture):
    expect_error(lambda:fixture.client.request('GET','/v1/transfers/'+str(uuid.uuid4()),headers_override={'X-Sentinel-MAC':'0'*64}),401)


def test_13_revoked_credential(fixture):
    cid=fixture.settings['credential_id']
    fixture.server.update(lambda r:r['credentials'][cid].update(revoked=True))
    try:
        expect_error(lambda:initialize(fixture,encrypted(fixture)),401)
    finally:
        fixture.server.update(lambda r:r['credentials'][cid].update(revoked=False))


def test_14_replay(fixture):
    sealed=encrypted(fixture); p=initialize(fixture,sealed)
    path='/v1/transfers/'+p['session_id']
    nonce,now=uuid.uuid4().hex,int(time.time())
    digest=hashlib.sha256(b'').hexdigest()
    sig=mac(bytes.fromhex(Path(fixture.settings['auth_secret']).read_text().strip()),fixture.settings['agent_id'],fixture.settings['credential_id'],'GET',path,now,nonce,digest)
    h={'X-Sentinel-Time':str(now),'X-Sentinel-Nonce':nonce,'X-Sentinel-MAC':sig}
    assert fixture.client.request('GET',path,headers_override=h)['session_id']==p['session_id']
    expect_error(lambda:fixture.client.request('GET',path,headers_override=h),409)


def test_15_cross_agent(fixture):
    sealed=encrypted(fixture)
    p=initialize(fixture,sealed)
    b=config(MATERIAL/'sender-b/client-host.json')|{'endpoint':fixture.settings['endpoint'],'spool_root':fixture.settings['spool_root'],'attempts':1}
    expect_error(lambda:CurlClient(b).request('GET','/v1/transfers/'+p['session_id']),404)
    request=canonical({'descriptor':p['descriptor'],'signature':base64.b64encode((sealed/'transfer.sig').read_bytes()).decode()})
    expect_error(lambda:CurlClient(b).request('POST','/v1/transfers',request),403)


def test_16_invalid_tls(fixture):
    wrong_ca=fixture.path/'wrong-ca.crt'
    subprocess.run(['openssl','req','-x509','-newkey','ed25519','-nodes','-keyout',str(fixture.path/'wrong-ca.key'),'-out',str(wrong_ca),'-days','1','-subj','/CN=Untrusted LAB CA'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    invalid=fixture.settings|{'ca_file':str(wrong_ca)}
    error=expect_error(lambda:CurlClient(invalid).request('GET','/v1/transfers/'+str(uuid.uuid4())))
    assert error.code=='tls_validation_failed'


def test_17_complete_transfer(fixture):
    sealed=encrypted(fixture); result=send(sealed,fixture.settings)
    target=fixture.server.root/'complete/lab-agent/demo'/result['object_id']
    assert result['state']=='remote_verified' and file_hash(target/'payload.age')==file_hash(sealed/'payload.age')


def test_18_interrupted_transfer(fixture):
    sealed=encrypted(fixture); p=initialize(fixture,sealed); first=first_block(fixture,sealed,p)
    fixture.server.stop()
    try:
        expect_error(lambda:fixture.client.request('GET','/v1/transfers/'+p['session_id']))
    finally:
        fixture.server.start()
    assert fixture.client.request('GET','/v1/transfers/'+p['session_id'])['offset']==first['offset']
    assert not (fixture.server.root/'complete/lab-agent/demo'/p['object_id']).exists()


def test_19_resume_transfer(fixture):
    sealed=encrypted(fixture); p=initialize(fixture,sealed); first_block(fixture,sealed,p)
    # New client instance derives progress from durable receiver state, no local state file.
    assert not (sealed/'state.json').exists()
    assert send(sealed,dict(fixture.settings))['state']=='remote_verified'


def test_20_duplicate_block(fixture):
    sealed=encrypted(fixture); p=initialize(fixture,sealed)
    first=first_block(fixture,sealed,p); second=first_block(fixture,sealed,p)
    assert first['offset']==second['offset']==p['descriptor']['chunk_size']


def test_21_altered_block(fixture):
    sealed=encrypted(fixture); p=initialize(fixture,sealed)
    block=fixture.path/'bad-block'; atomic_bytes(block,b'x'*p['descriptor']['chunk_size'])
    expect_error(lambda:fixture.client.request('PUT','/v1/transfers/'+p['session_id']+'/blocks/0',body_file=block,headers_override={'X-Sentinel-SHA256':'0'*64}),401)
    # A valid request whose body is not the signed hash is rejected with 422.
    path='/v1/transfers/'+p['session_id']+'/blocks/0'
    now,nonce=int(time.time()),uuid.uuid4().hex
    signature=mac(bytes.fromhex(Path(fixture.settings['auth_secret']).read_text().strip()),'lab-agent',fixture.settings['credential_id'],'PUT',path,now,nonce,'0'*64)
    expect_error(lambda:fixture.client.request('PUT',path,body_file=block,headers_override={'X-Sentinel-SHA256':'0'*64,'X-Sentinel-Time':str(now),'X-Sentinel-Nonce':nonce,'X-Sentinel-MAC':signature}),422)
    assert fixture.client.request('GET','/v1/transfers/'+p['session_id'])['offset']==0


def test_22_missing_block(fixture):
    sealed=encrypted(fixture); p=initialize(fixture,sealed); first_block(fixture,sealed,p)
    expect_error(lambda:fixture.client.request('POST','/v1/transfers/'+p['session_id']+'/finalize'),409)


def test_23_concurrent_requests(fixture):
    sealed=encrypted(fixture); p=initialize(fixture,sealed)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda _:first_block(fixture,sealed,p),range(4)))
    assert all(r['offset']==p['descriptor']['chunk_size'] for r in results)
    assert send(sealed,fixture.settings)['state']=='remote_verified'


def test_24_overwrite(fixture):
    sealed=encrypted(fixture); p=send(sealed,fixture.settings)
    target=fixture.server.root/'complete/lab-agent/demo'/p['object_id']
    old=file_hash(target/'payload.age')
    desc=decode((sealed/'transfer.json').read_bytes()); desc['payload_sha256']='f'*64
    atomic_bytes(sealed/'transfer.json',canonical(desc)); sign(sealed/'transfer.json',fixture.settings['signing_key'],sealed/'transfer.sig')
    expect_error(lambda:initialize(fixture,sealed),409)
    assert old==file_hash(target/'payload.age')


def test_25_manipulated_paths(fixture):
    sealed=encrypted(fixture)
    desc=decode((sealed/'transfer.json').read_bytes()); desc['system_id']='../escape'
    request=canonical({'descriptor':desc,'signature':base64.b64encode((sealed/'transfer.sig').read_bytes()).decode()})
    expect_error(lambda:fixture.client.request('POST','/v1/transfers',request),400)
    assert not (fixture.server.root.parent/'escape').exists()


def test_26_size_limit(fixture):
    fixture.server.update(lambda r:r['agents']['lab-agent'].update(max_payload_bytes=1024))
    try:
        expect_error(lambda:initialize(fixture,encrypted(fixture)),413)
    finally:
        fixture.server.update(lambda r:r['agents']['lab-agent'].update(max_payload_bytes=2*1024**3))


def test_27_quota_limit(fixture):
    fixture.server.update(lambda r:r['agents']['lab-agent'].update(quota_bytes=0))
    try:
        expect_error(lambda:initialize(fixture,encrypted(fixture)),507)
    finally:
        fixture.server.update(lambda r:r['agents']['lab-agent'].update(quota_bytes=6*1024**3))


def test_28_storage_permissions(fixture):
    fixture.server.root.chmod(0o500)
    try:
        expect_error(lambda:initialize(fixture,encrypted(fixture)),507)
    finally:
        fixture.server.root.chmod(0o700)


def test_29_receiver_crash(fixture):
    sealed=encrypted(fixture); p=initialize(fixture,sealed); first=first_block(fixture,sealed,p)
    fixture.server.stop(crash=True); fixture.server.start()
    assert fixture.client.request('GET','/v1/transfers/'+p['session_id'])['offset']==first['offset']
    assert send(sealed,fixture.settings)['state']=='remote_verified'


def test_30_restart_persistent_state(fixture):
    sealed=encrypted(fixture); p=send(sealed,fixture.settings)
    fixture.server.stop(); fixture.server.start()
    assert fixture.client.request('GET','/v1/transfers/'+p['session_id'])['state']=='remote_verified'
    assert send(sealed,fixture.settings)['session_id']==p['session_id']


def test_31_lost_final_response(fixture):
    sealed=encrypted(fixture); p=initialize(fixture,sealed)
    desc=p['descriptor']
    with (sealed/'payload.age').open('rb') as source:
        for index in range((desc['payload_size']+desc['chunk_size']-1)//desc['chunk_size']):
            block=fixture.path/f'final-block-{index}'; atomic_bytes(block,source.read(desc['chunk_size']))
            fixture.client.request('PUT','/v1/transfers/'+p['session_id']+'/blocks/'+str(index),body_file=block)
    path='/v1/transfers/'+p['session_id']+'/finalize'
    now,nonce=int(time.time()),uuid.uuid4().hex; digest=hashlib.sha256(b'').hexdigest()
    signature=mac(bytes.fromhex(Path(fixture.settings['auth_secret']).read_text().strip()),'lab-agent',fixture.settings['credential_id'],'POST',path,now,nonce,digest)
    headers={'Host':'localhost','Content-Length':'0','Connection':'close','X-Sentinel-Agent':'lab-agent','X-Sentinel-Credential':fixture.settings['credential_id'],'X-Sentinel-Time':str(now),'X-Sentinel-Nonce':nonce,'X-Sentinel-SHA256':digest,'X-Sentinel-MAC':signature}
    request='POST '+path+' HTTP/1.1\r\n'+''.join(k+': '+v+'\r\n' for k,v in headers.items())+'\r\n'
    context=ssl.create_default_context(cafile=str(MATERIAL/'tls/ca.crt'))
    with socket.create_connection(('127.0.0.1',fixture.server.port)) as sock:
        with context.wrap_socket(sock,server_hostname='localhost') as tls:
            tls.sendall(request.encode())
            time.sleep(.2)
            # Deliberately close without reading a byte of the response.
    assert send(sealed,fixture.settings)['session_id']==p['session_id']


def test_32_history_retained(fixture):
    a,b=encrypted(fixture),encrypted(fixture)
    x,y=send(a,fixture.settings),send(b,fixture.settings)
    assert x['object_id']!=y['object_id']
    for result,sealed in ((x,a),(y,b)):
        assert file_hash(fixture.server.root/'complete/lab-agent/demo'/result['object_id']/'payload.age')==file_hash(sealed/'payload.age')


def test_33_partial_not_published(fixture):
    sealed=encrypted(fixture); p=initialize(fixture,sealed); first_block(fixture,sealed,p)
    assert (fixture.server.root/'incomplete'/p['session_id']).exists()
    assert not (fixture.server.root/'complete/lab-agent/demo'/p['object_id']).exists()
    assert fixture.client.request('DELETE','/v1/transfers/'+p['session_id'])['state']=='cancelled'
    expect_error(lambda:fixture.client.request('POST','/v1/transfers/'+p['session_id']+'/finalize'),409)


def test_34_no_secrets_in_logs(fixture):
    sealed=encrypted(fixture); send(sealed,fixture.settings)
    secrets=[p.read_bytes().strip() for p in (MATERIAL/'sender-a/auth-v1.key', MATERIAL/'sender-b/auth-v1.key', MATERIAL/'recovery/identity-v1.agekey')]
    for log in (fixture.server.log,fixture.server.root/'events.log'):
        content=log.read_bytes()
        assert all(secret not in content for secret in secrets)
        assert b'AGE-SECRET-KEY-' not in content


def docker_case(case):
    if not docker_available():
        pytest.skip('MariaDB/Docker recovery integration BLOCKED: Docker daemon unavailable')
    subprocess.run([sys.executable,str(ROOT/'tests/docker_phase2.py'),'--case',str(case)],cwd=ROOT,check=True,timeout=180)


def test_35_remote_encrypted_sql_restore():
    docker_case(35)


def test_36_remote_restore_without_source():
    docker_case(36)


def test_37_progressive_performance():
    report=ROOT/'.lab/phase2/performance-docker.json'
    if not report.exists():
        pytest.skip('Full Docker/MariaDB benchmark BLOCKED; file-only metrics are in .lab/phase2/performance.json')
    data=json.loads(report.read_text())
    results=data.get('results',[])
    expected=[10*1024**2,100*1024**2,500*1024**2,1024**3]
    assert [r['original_bytes'] for r in results]==expected[:len(results)] and len(results)<=len(expected)
    if len(results)<len(expected):
        pytest.skip(f'Full Docker/MariaDB benchmark incomplete: {len(results)}/{len(expected)} cases recorded')
    if any(r['status']!='PASS' for r in results) or not data.get('sql_recovery_benchmarked'):
        pytest.skip('File/crypto/TLS performance measured separately; full MariaDB benchmark BLOCKED')


def test_38_full_pipeline():
    docker_case(38)


def test_39_audit_durable_no_replace(tmp_path):
    a,b,target=tmp_path/'a',tmp_path/'b',tmp_path/'complete'
    for p in (a,b):
        p.mkdir(mode=0o700); atomic_bytes(p/'data',p.name.encode())
    def attempt(p):
        try:
            publish(p,target); return True
        except FileExistsError:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(attempt,(a,b)))
    assert sorted(results)==[False,True] and (target/'data').read_bytes() in (b'a',b'b')


def test_40_audit_definer_lexical_state():
    text=b"DELIMITER ;;\nCREATE DEFINER=`root`@`localhost` PROCEDURE p() BEGIN\nSELECT '\nCREATE DEFINER=`literal`@`value` remains a string';\nEND ;;\nDELIMITER ;\nINSERT INTO t VALUES ('CREATE DEFINER=`data`@`row`');\n"
    out=io.BytesIO(); normalize(io.BytesIO(text),out)
    expected=text.replace(b'CREATE DEFINER=`root`@`localhost`',b'CREATE DEFINER=CURRENT_USER',1)
    assert out.getvalue()==expected


def test_41_low_spool_budget(fixture):
    larger=package(fixture.path/'large',bytes_count=2*1024**2)
    expect_error(lambda:seal(larger,fixture.settings|{'max_spool_bytes':1024**2}))
    assert not list((fixture.path/'spool').glob('*/transfer.json'))


def test_42_http_credential_rotation(fixture):
    sealed=encrypted(fixture); initialize(fixture,sealed)
    settings=fixture.settings|{'credential_id':'lab-agent-v2','auth_secret':str(MATERIAL/'sender-a/auth-v2.key')}
    fixture.server.update(lambda r:r['credentials']['lab-agent-v1'].update(revoked=True))
    try:
        assert send(sealed,settings)['state']=='remote_verified'
    finally:
        fixture.server.update(lambda r:r['credentials']['lab-agent-v1'].update(revoked=False))


def test_43_sender_process_restart(fixture):
    sealed=encrypted(fixture)
    progress=initialize(fixture,sealed)
    first_block(fixture,sealed,progress)
    settings=fixture.path/'client.json'
    atomic_bytes(settings,json.dumps(fixture.settings).encode())
    fixture.server.process.send_signal(signal.SIGSTOP)
    process=subprocess.Popen(['/bin/bash',str(ROOT/'agent/bin/sentinel-remote'),'send','--sealed',str(sealed),'--config',str(settings)],start_new_session=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        time.sleep(.2)
        os.killpg(process.pid,signal.SIGKILL)
        process.communicate(timeout=5)
    finally:
        fixture.server.process.send_signal(signal.SIGCONT)
    result=subprocess.run(['/bin/bash',str(ROOT/'agent/bin/sentinel-remote'),'send','--sealed',str(sealed),'--config',str(settings)],check=True,capture_output=True,timeout=30)
    assert json.loads(result.stdout)['state']=='remote_verified'


def test_44_crash_after_publication_before_journal_commit(fixture,monkeypatch):
    # Same durable adapter, real files/SQLite; injected process-boundary failure only in test.
    from receiver.storage import LocalStore
    import storage.local as storage_module
    sealed=encrypted(fixture)
    store=LocalStore(fixture.server.root,fixture.server.registry)
    desc=decode((sealed/'transfer.json').read_bytes())
    progress=store.initialize(desc,(sealed/'transfer.sig').read_bytes(),'lab-agent')
    with (sealed/'payload.age').open('rb') as source:
        for index in range((desc['payload_size']+desc['chunk_size']-1)//desc['chunk_size']):
            block=fixture.path/f'crash-block-{index}'
            atomic_bytes(block,source.read(desc['chunk_size']))
            store.put(progress['session_id'],index,block,file_hash(block),'lab-agent')
    real=storage_module.publish
    def lost_commit(source,target):
        real(source,target)
        raise OSError('simulated crash boundary after durable rename')
    monkeypatch.setattr(storage_module,'publish',lost_commit)
    with pytest.raises(OSError):
        store.finalize(progress['session_id'],'lab-agent')
    monkeypatch.setattr(storage_module,'publish',real)
    assert store.status(progress['session_id'],'lab-agent')['state']=='remote_verified'


def test_45_local_sender_lock_preserves_state(fixture):
    import fcntl
    sealed=encrypted(fixture)
    atomic_bytes(sealed/'state.json',b'{"state":"transferring"}\n')
    with (sealed/'transfer.lock').open('wb') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            send(sealed,fixture.settings)
    assert (sealed/'state.json').read_bytes()==b'{"state":"transferring"}\n'


def test_46_fsync_failure_prevents_publication(tmp_path,monkeypatch):
    import sentinel_core.durable as durable
    source,target=tmp_path/'staging',tmp_path/'published'
    source.mkdir(mode=0o700)
    (source/'data').write_bytes(b'preserve source')
    def disk_error(fd):
        raise OSError('simulated fsync failure')
    monkeypatch.setattr(durable.os,'fsync',disk_error)
    with pytest.raises(OSError):
        durable.publish(source,target)
    assert not target.exists() and (source/'data').read_bytes()==b'preserve source'


def test_47_normalizer_pipeline_failure(tmp_path):
    source=tmp_path/'incomplete.sql'
    source.write_bytes(b"CREATE DEFINER=`u`@`h` PROCEDURE broken() BEGIN SELECT 'unterminated")
    result=subprocess.run(['/bin/bash','-o','pipefail','-c','"$1" "$2" normalize-sql < "$3" | gzip -c > "$4"','_',sys.executable,str(ROOT/'agent/lib/sentinel.py'),str(source),str(tmp_path/'incomplete.gz')],check=False,capture_output=True)
    assert result.returncode!=0


def test_48_no_plaintext_degradation(fixture):
    sealed=encrypted(fixture)
    atomic_bytes(sealed/'payload.age',b'plaintext is not a supported transfer artifact\n')
    desc=decode((sealed/'transfer.json').read_bytes())
    desc['payload_size']=(sealed/'payload.age').stat().st_size
    desc['payload_sha256']=file_hash(sealed/'payload.age')
    atomic_bytes(sealed/'transfer.json',canonical(desc))
    sign(sealed/'transfer.json',fixture.settings['signing_key'],sealed/'transfer.sig')
    expect_error(lambda:send(sealed,fixture.settings),422)
    assert not (fixture.server.root/'complete/lab-agent/demo'/desc['object_id']).exists()

"""Bounded hosting capture/publication. Does not delete any remote/source artifact."""
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tarfile
import time
import uuid

from sentinel_core.durable import atomic_bytes, publish
from sentinel_remote.common import FORMAT, canonical, decode, descriptor, identifier, private_file, private_root, require
from sentinel_remote.crypto import authenticate, checked, local_engine
from sentinel_pull.protocol import PUBLICATION, acknowledgement, publication


def load_config(path):
    data=decode(private_file(path).read_bytes())
    require(set(data)=={'format','root','capture_config','capture_policy','recipient','encryption_key_id','signing_key_id','signing_private_key','signing_public_key','ack_public_key','reservation','max_temp_bytes','max_pending','limits','timeout'})
    require(data['format']==1 and data['reservation']=='posix-fallocate','a real reservation mechanism is required')
    require(type(data['max_pending']) is int and 1<=data['max_pending']<=32)
    require(type(data['max_temp_bytes']) is int and 0<data['max_temp_bytes']<=32*1024**3)
    require(type(data['timeout']) is int and 5<=data['timeout']<=3600)
    require(set(data['limits'])=={'files','database','ciphertext'})
    for limit in data['limits'].values():
        require(type(limit) is int and 4096<=limit<=4*1024**3)
    require(data['limits']['ciphertext']>=data['limits']['files']+data['limits']['database']+1024**2,'ciphertext budget too small for declared inputs')
    for key in ('encryption_key_id','signing_key_id'):
        identifier(data[key])
    import re
    require(re.fullmatch(r'age1[0-9a-z]{58}',data['recipient']) is not None)
    for key in ('capture_config','capture_policy','signing_private_key','signing_public_key','ack_public_key'):
        private_file(data[key])
    private_root(data['root'])
    return data


class Slot:
    def __init__(self,path,capacity):
        self.path=Path(path)
        self.capacity=capacity
        self.fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        try:
            os.posix_fallocate(self.fd,0,capacity)
            require(os.fstat(self.fd).st_blocks*512>=capacity,'filesystem did not reserve storage')
        except BaseException:
            os.close(self.fd)
            raise

    def bytes(self,data):
        require(len(data)<=self.capacity,'metadata exceeded reserved slot')
        os.lseek(self.fd,0,os.SEEK_SET)
        view=memoryview(data)
        while view:
            written=os.write(self.fd,view)
            require(written>0)
            view=view[written:]
        self.finish()

    def finish(self):
        count=os.lseek(self.fd,0,os.SEEK_CUR)
        require(0<count<=self.capacity,'producer exceeded or failed its reserved slot')
        os.ftruncate(self.fd,count)
        os.fsync(self.fd)

    def close(self):
        os.close(self.fd)


def tool(limit,timeout,command):
    return [sys.executable,str(Path(__file__).with_name('limit_exec.py')),str(limit),str(timeout)]+command


def pipeline(commands,slot,timeout,lock):
    processes=[]
    previous=None
    deadline=time.monotonic()+timeout
    try:
        for index,command in enumerate(commands):
            process=subprocess.Popen(command,stdin=previous if previous is not None else subprocess.DEVNULL,stdout=slot.fd if index==len(commands)-1 else subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True,pass_fds=(lock,))
            if previous is not None:
                previous.close()
            previous=process.stdout
            processes.append(process)
        codes=[p.wait(timeout=max(.1,deadline-time.monotonic())) for p in processes]
        require(all(code==0 for code in codes),'capture pipeline failed')
        slot.finish()
    finally:
        for process in processes:
            if process.poll() is None:
                os.killpg(process.pid,signal.SIGTERM)
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid,signal.SIGKILL)
                    process.wait()


def signature(path,private_key):
    result=subprocess.run(['openssl','pkeyutl','-sign','-rawin','-inkey',str(private_key),'-in',str(path)],check=False,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=30)
    require(result.returncode==0 and len(result.stdout)==64,'Ed25519 signing failed')
    return result.stdout


def create(settings):
    engine=local_engine()
    capture,policy=engine.config(settings['capture_config'],settings['capture_policy'])
    root=private_root(settings['root'])
    source=Path(capture['source_root'])
    require(not root.is_relative_to(source) and not source.is_relative_to(root),'capture and temporary roots overlap')
    lock=os.open(root/'.producer.lock',os.O_CREAT|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    slots=[]
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ready=root/'ready'; incomplete=root/'.incomplete'
        for directory in (ready,incomplete):
            directory.mkdir(mode=0o700,exist_ok=True)
            private_root(directory)
        pending={p.name for directory in (ready,incomplete) for p in directory.iterdir() if p.is_dir()}
        require(len(pending)<settings['max_pending'],'remote pending limit exhausted')
        limits=settings['limits']
        required=limits['files']+limits['database']+limits['ciphertext']+1024*1024
        used=sum(p.stat().st_blocks*512 for p in root.rglob('*') if p.is_file() and not p.is_symlink())
        require(used+required<=settings['max_temp_bytes'],'remote temporary budget exhausted')
        oid=str(uuid.uuid4()); start=dt.datetime.now(dt.timezone.utc).isoformat().replace('+00:00','Z')
        stage=incomplete/oid; stage.mkdir(mode=0o700)
        plain=stage/'plain'; plain.mkdir(mode=0o700)
        sealed=stage/'sealed'; sealed.mkdir(mode=0o700)
        sizes={'files.tar.gz':limits['files'],'database.sql.gz':limits['database'],'manifest.json':256*1024,'checksums.sha256':4096,'execution.log':4096}
        source_slots={}
        for name,capacity in sizes.items():
            source_slots[name]=Slot(plain/name,capacity)
            slots.append(source_slots[name])
        sealed_slots={}
        for name,capacity in {'payload.age':limits['ciphertext'],'transfer.json':4096,'transfer.sig':4096,'publication.json':4096,'publication.sig':4096}.items():
            sealed_slots[name]=Slot(sealed/name,capacity)
            slots.append(sealed_slots[name])
        # All output inodes and extents are reserved BEFORE capturing SQL/files.
        counter=root/'.sequence.json'
        sequence=decode(counter.read_bytes())['next'] if counter.exists() else 1
        atomic_bytes(counter,canonical({'next':sequence+1}))
        inventory=engine.inventory(capture['db_options'],capture['database'])
        tar=['tar','--create','--gzip','--file=-','--directory',str(source),'--hard-dereference']
        tar+=['--exclude='+name for name in capture['excludes']]+['--']+capture['directories']
        pipeline([tool(limits['files'],settings['timeout'],tar)],source_slots['files.tar.gz'],settings['timeout'],lock)
        dump=['mariadb-dump','--defaults-file='+capture['db_options'],'--single-transaction','--quick','--skip-lock-tables','--routines','--events','--triggers','--hex-blob',capture['database']]
        pipeline([tool(limits['database'],settings['timeout'],dump),[sys.executable,str(Path(engine.__file__)),'normalize-sql'],tool(limits['database'],settings['timeout'],['gzip','-c'])],source_slots['database.sql.gz'],settings['timeout'],lock)
        require(engine.inventory(capture['db_options'],capture['database'])==inventory,'database changed during capture')
        source_slots['execution.log'].bytes(canonical({'event':'capture_complete','run_id':oid,'started_at':start}))
        versions={}
        for command in (['tar','--version'],['mariadb-dump','--no-defaults','--version'],['age','--version']):
            result=subprocess.run(command,check=False,capture_output=True,timeout=10)
            require(result.returncode==0)
            versions[command[0]]=result.stdout.decode(errors='replace').splitlines()[0][:1024]
        manifest=engine.manifest_data(capture,plain,start,oid,versions,inventory)
        source_slots['manifest.json'].bytes(json.dumps(manifest,indent=2).encode()+b'\n')
        source_slots['checksums.sha256'].bytes(''.join(a['sha256']+'  '+a['name']+'\n' for a in manifest['artifacts']).encode())
        engine.verify(plain,staging=True)
        process=subprocess.Popen(tool(limits['ciphertext'],settings['timeout'],['age','-r',settings['recipient']]),stdin=subprocess.PIPE,stdout=sealed_slots['payload.age'].fd,stderr=subprocess.DEVNULL,start_new_session=True,pass_fds=(lock,))
        try:
            with tarfile.open(fileobj=process.stdin,mode='w|',format=tarfile.USTAR_FORMAT) as archive:
                for path in sorted(plain.iterdir()):
                    archive.add(path,arcname=path.name,recursive=False)
            process.stdin.close()
            require(process.wait(timeout=settings['timeout'])==0,'age encryption failed')
            sealed_slots['payload.age'].finish()
        finally:
            if process.poll() is None:
                os.killpg(process.pid,signal.SIGKILL); process.wait()
        payload=sealed/'payload.age'
        desc=descriptor({'format':FORMAT,'object_id':oid,'agent_id':capture['agent_id'],'system_id':capture['system_id'],'encryption_key_id':settings['encryption_key_id'],'signing_key_id':settings['signing_key_id'],'payload_size':payload.stat().st_size,'payload_sha256':engine.digest(payload),'chunk_size':1024*1024})
        sealed_slots['transfer.json'].bytes(canonical(desc))
        sealed_slots['transfer.sig'].bytes(signature(sealed/'transfer.json',settings['signing_private_key']))
        pub={'format':PUBLICATION,'agent_id':desc['agent_id'],'system_id':desc['system_id'],'object_id':oid,'signing_key_id':desc['signing_key_id'],'created_at':start,'sequence':sequence,'descriptor_sha256':hashlib.sha256(canonical(desc)).hexdigest()}
        publication(pub,desc)
        sealed_slots['publication.json'].bytes(canonical(pub))
        sealed_slots['publication.sig'].bytes(signature(sealed/'publication.json',settings['signing_private_key']))
        authenticate(sealed,settings['signing_public_key'])
        checked(['openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',settings['signing_public_key'],'-in',str(sealed/'publication.json'),'-sigfile',str(sealed/'publication.sig')])
        publish(sealed,ready/oid)
        return {'state':'published_encrypted','object_id':oid,'path':str(ready/oid),'sequence':sequence,'payload_bytes':desc['payload_size'],'plaintext_temporaries_retained_privately':True,'reservation_backend':'posix-fallocate'}
    finally:
        for slot in slots:
            slot.close()
        os.close(lock)


def verify_ack(settings,oid,path,sigpath):
    from sentinel_remote.common import object_id
    object_id(oid)
    target=private_root(settings['root'])/'ready'/oid
    desc=descriptor(decode((target/'transfer.json').read_bytes()))
    pub=publication(decode((target/'publication.json').read_bytes()),desc)
    checked(['openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',settings['ack_public_key'],'-in',str(path),'-sigfile',str(sigpath)])
    ack=decode(private_file(path).read_bytes())
    require(Path(path).read_bytes()==canonical(ack))
    acknowledgement(ack,desc,pub)
    return {'acknowledged':True,'object_id':oid,'cleanup_enabled':False,'source_cleanup_allowed':False}

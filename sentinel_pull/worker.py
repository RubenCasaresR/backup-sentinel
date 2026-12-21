"""Streaming FTPS downloader; only fully authenticated ciphertext is published locally."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import datetime as dt
import fcntl
import ftplib
import hashlib
import os
from pathlib import Path, PurePosixPath
import socket
import ssl
import time
import uuid

from cryptography.exceptions import InvalidSignature

from sentinel_core.durable import atomic_bytes
from sentinel_remote.common import canonical, decode, descriptor, file_hash, identifier, object_id, private_file, require
from sentinel_pull.protocol import ACK, BUNDLE, publication
from sentinel_pull.repository import LocalRepository
from sentinel_pull.signatures import sign, verify


def settings(path):
    data=decode(private_file(path).read_bytes())
    require(set(data)=={'format','repository','accounts','concurrency','ack_private_key'} and data['format']==1)
    require(type(data['concurrency']) is int and 1<=data['concurrency']<=4)
    private_file(data['ack_private_key'])
    repo=data['repository']
    require(set(repo)=={'root','max_bytes','reserve_bytes','volume'})
    require(type(repo['max_bytes']) is int and repo['max_bytes']>0 and type(repo['reserve_bytes']) is int and repo['reserve_bytes']>=0)
    require(isinstance(data['accounts'],list) and 1<=len(data['accounts'])<=64)
    seen=set()
    for account in data['accounts']:
        require(set(account)=={'id','agent_id','system_id','host','port','username','password_file','ca_file','remote_root','signing_keys','max_object_bytes','block_bytes','attempts','timeout','max_age_seconds'})
        for key in ('id','agent_id','system_id'):
            identifier(account[key])
        require(account['id'] not in seen)
        seen.add(account['id'])
        require(isinstance(account['host'],str) and account['host'] and all(c.isalnum() or c in '.-' for c in account['host']))
        require(type(account['port']) is int and 1<=account['port']<=65535)
        require(isinstance(account['username'],str) and account['username'] and not any(c in account['username'] for c in '\r\n\x00'))
        for key in ('password_file','ca_file'):
            private_file(account[key])
        for key,path in account['signing_keys'].items():
            identifier(key)
            private_file(path)
        for key,low,high in (('block_bytes',4096,1024*1024),('attempts',1,5),('timeout',1,120),('max_object_bytes',1,8*1024**3),('max_age_seconds',60,10*366*86400)):
            require(type(account[key]) is int and low<=account[key]<=high)
        root=account['remote_root']
        require(root.startswith('/') and (root=='/' or str(PurePosixPath(root))==root) and '..' not in root.split('/') and not any(c in root for c in '\r\n\x00'))
    return data


@contextmanager
def connection(account):
    context=ssl.create_default_context(cafile=account['ca_file'])
    context.minimum_version=ssl.TLSVersion.TLSv1_2
    ftp=ftplib.FTP_TLS(context=context,timeout=account['timeout'])
    ftp.set_debuglevel(0)
    try:
        ftp.connect(account['host'],account['port'])
        ftp.login(account['username'],private_file(account['password_file']).read_text().strip())
        ftp.prot_p()
        ftp.set_pasv(True)
        ftp.cwd(account['remote_root'])
        yield ftp
    finally:
        ftp.close()


def metadata(ftp,path,limit=16384):
    chunks=[]
    count=0
    def receive(chunk):
        nonlocal count
        count+=len(chunk)
        require(count<=limit,'remote metadata limit')
        chunks.append(chunk)
    ftp.retrbinary('RETR '+path,receive,blocksize=4096)
    return b''.join(chunks)


def validated_metadata(ftp,oid,account):
    object_id(oid)
    raw=metadata(ftp,oid+'/transfer.json')
    desc=descriptor(decode(raw))
    require(raw==canonical(desc))
    require(desc['object_id']==oid and desc['agent_id']==account['agent_id'] and desc['system_id']==account['system_id'],'identity or path mismatch')
    require(desc['payload_size']<=account['max_object_bytes'],'object size limit')
    key=account['signing_keys'][desc['signing_key_id']]
    signature=metadata(ftp,oid+'/transfer.sig',64)
    verify(raw,signature,key)
    pub_raw=metadata(ftp,oid+'/publication.json')
    pub=decode(pub_raw)
    require(pub_raw==canonical(pub))
    publication(pub,desc,now=time.time(),max_age=account['max_age_seconds'])
    pub_signature=metadata(ftp,oid+'/publication.sig',64)
    verify(pub_raw,pub_signature,key)
    ftp.voidcmd('TYPE I')
    require(ftp.size(oid+'/payload.age')==desc['payload_size'],'incomplete remote object')
    return desc,pub,signature,pub_signature


class DownloadWorker:
    def __init__(self,config):
        self.config=config
        self.repository=LocalRepository(config['repository'])

    def validate_local(self,path,row):
        require({p.name for p in path.iterdir()}==BUNDLE,'local object contains unexpected entries')
        for name in BUNDLE:
            require((path/name).is_file() and not (path/name).is_symlink())
        account=next(a for a in self.config['accounts'] if a['id']==row['account'])
        desc=decode(row['descriptor'])
        require((path/'transfer.json').read_bytes()==row['descriptor'] and (path/'publication.json').read_bytes()==row['publication'])
        verify(row['descriptor'],(path/'transfer.sig').read_bytes(),account['signing_keys'][desc['signing_key_id']])
        verify(row['publication'],(path/'publication.sig').read_bytes(),account['signing_keys'][desc['signing_key_id']])
        payload=path/'payload.age'
        require(payload.stat().st_size==desc['payload_size'] and file_hash(payload)==desc['payload_sha256'],'ciphertext integrity')
        with payload.open('rb') as stream:
            magic=b'age-encryption.org/v1\n'
            require(stream.read(len(magic))==magic,'ciphertext format')

    def ack(self,row):
        desc,pub=decode(row['descriptor']),decode(row['publication'])
        data={'format':ACK,'receipt_id':str(uuid.uuid5(uuid.NAMESPACE_URL,row['pub_hash'])),'agent_id':row['agent'],'system_id':row['system'],'object_id':row['object_id'],'publication_sha256':row['pub_hash'],'payload_sha256':desc['payload_sha256'],'verified_at':dt.datetime.now(dt.timezone.utc).isoformat().replace('+00:00','Z'),'disposition':'stored_verified','cleanup_authorized':False}
        root=self.repository.root/'acks'
        name=row['account']+'-'+row['object_id']
        atomic_bytes(root/(name+'.json'),canonical(data))
        atomic_bytes(root/(name+'.sig'),sign(canonical(data),self.config['ack_private_key']))

    def download(self,account,oid):
        repo=self.repository
        with connection(account) as ftp:
            desc,pub,signature,pub_signature=validated_metadata(ftp,oid,account)
        row=repo.admit(account['id'],desc,pub,signature,pub_signature)
        existing=repo.verified_existing(row,self.validate_local)
        if existing:
            self.ack(row)
            return {'state':'already_verified','object_id':oid,'path':str(existing)}
        stage=repo.staging(row)
        for name,value in (('transfer.json',canonical(desc)),('transfer.sig',signature),('publication.json',canonical(pub)),('publication.sig',pub_signature)):
            atomic_bytes(stage/name,value)
        if (stage/'payload.age').exists():
            self.validate_local(stage,row)
            target=repo.commit(row,stage,self.validate_local)
            self.ack(row)
            return {'state':'verified','object_id':oid,'path':str(target),'bytes':row['size']}
        part=stage/'payload.age.part'
        if not part.exists():
            atomic_bytes(part,b'')
        require(part.is_file() and not part.is_symlink())
        error_code='download_failed'
        for attempt in range(account['attempts']):
            try:
                repo.check()
                with part.open('r+b') as output:
                    if row['error'] in ('integrity','remote_changed'):
                        row['offset']=0
                    require(output.seek(0,2)>=row['offset'],'partial shorter than committed offset')
                    output.truncate(row['offset'])
                    output.seek(row['offset'])
                    offset=row['offset']
                    checkpoint=offset
                    def receive(chunk):
                        nonlocal offset,checkpoint
                        repo.check()
                        require(offset+len(chunk)<=row['size'],'remote object grew during download')
                        output.write(chunk)
                        offset+=len(chunk)
                        if offset-checkpoint>=1024*1024:
                            output.flush(); os.fsync(output.fileno())
                            repo.update(row,offset=offset,state='downloading',error='')
                            checkpoint=offset
                    try:
                        with connection(account) as ftp:
                            current=validated_metadata(ftp,oid,account)
                            require(current==(desc,pub,signature,pub_signature),'remote_changed')
                            try:
                                ftp.retrbinary('RETR '+oid+'/payload.age',receive,blocksize=account['block_bytes'],rest=offset or None)
                            except ftplib.error_perm as error:
                                if offset and str(error).startswith(('500','501','502','504')):
                                    output.seek(0); output.truncate(0); offset=checkpoint=0
                                    repo.update(row,offset=0,error='')
                                    repo.event('restart_without_rest',account['id'],oid)
                                    ftp.retrbinary('RETR '+oid+'/payload.age',receive,blocksize=account['block_bytes'])
                                else:
                                    raise
                            require(validated_metadata(ftp,oid,account)==current,'remote_changed')
                    finally:
                        output.flush(); os.fsync(output.fileno())
                        repo.update(row,offset=offset,state='incomplete')
                require(offset==row['size'] and file_hash(part)==desc['payload_sha256'],'integrity')
                os.rename(part,stage/'payload.age')
                target=repo.commit(row,stage,self.validate_local)
                self.ack(row)
                return {'state':'verified','object_id':oid,'path':str(target),'bytes':offset}
            except (ssl.SSLCertVerificationError,InvalidSignature):
                repo.update(row,state='rejected',error='authentication')
                raise
            except (OSError,EOFError,ValueError,ftplib.Error) as error:
                error_code='integrity' if isinstance(error,ValueError) and str(error) in ('integrity','ciphertext integrity','ciphertext format') else ('remote_changed' if isinstance(error,ValueError) and str(error)=='remote_changed' else 'download_failed')
                repo.update(row,state='incomplete',error=error_code)
                repo.event('download_incomplete',account['id'],oid,error_code,row['offset'])
                if attempt+1<account['attempts']:
                    time.sleep(min(2**attempt,4))
        raise ValueError(error_code)

    def account(self,account):
        failures=0
        results=[]
        try:
            with connection(account) as ftp:
                candidates=[]
                for name,facts in ftp.mlsd():
                    require(len(candidates)<10000,'listing limit')
                    if facts.get('type')=='dir':
                        object_id(name)
                        candidates.append(name)
            for oid in sorted(candidates):
                try:
                    results.append(self.download(account,oid))
                except (OSError,EOFError,ValueError,KeyError,InvalidSignature,ftplib.Error):
                    failures+=1
                    self.repository.event('object_rejected',account['id'],oid,'verification_or_transport')
        except (OSError,EOFError,ValueError,KeyError,InvalidSignature,ftplib.Error):
            failures+=1
            self.repository.event('account_unavailable',account['id'],code='tls_auth_or_network')
        return {'account':account['id'],'results':results,'failures':failures}

    def once(self):
        self.repository.check()
        fd=os.open(self.repository.root/'worker.lock',os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with ThreadPoolExecutor(max_workers=self.config['concurrency']) as pool:
                results=list(pool.map(self.account,self.config['accounts']))
            return {'accounts':results,'failures':sum(r['failures'] for r in results),'verified':sum(sum(x['state']=='verified' for x in r['results']) for r in results),'already_verified':sum(sum(x['state']=='already_verified' for x in r['results']) for r in results)}
        finally:
            os.close(fd)

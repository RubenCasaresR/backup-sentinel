"""Host-backed local repository with durable journal and fail-closed volume identity."""
from contextlib import contextmanager
import datetime as dt
import os
from pathlib import Path
import sqlite3
import stat
import uuid

from sentinel_core.durable import atomic_bytes, publish, sync_dir, sync_tree
from sentinel_remote.common import canonical, decode, file_hash, identifier, object_id, private_root, require


class VolumeGuard:
    def __init__(self,root,volume):
        self.root=Path(root)
        self.volume=volume

    def check_mount(self):
        require(self.volume['kind'] in ('wsl','external'))
        if self.volume['kind']=='external':
            mount=Path(self.volume['mountpoint'])
            require(mount.is_absolute() and mount==mount.resolve() and os.path.ismount(mount),'external volume not mounted')
            require(self.root.is_relative_to(mount) and self.root!=mount,'repository outside external mount')
            if self.root.exists():
                require(self.root.stat().st_dev==mount.stat().st_dev,'external device mismatch')

    def check(self):
        self.check_mount()
        root=private_root(self.root)
        marker=root/'.volume.json'
        require(marker.is_file() and not marker.is_symlink())
        require(decode(marker.read_bytes())=={'format':1,'volume_id':self.volume['volume_id']},'volume identity mismatch')
        return root.stat().st_dev


def initialize(root,volume):
    root=Path(root)
    require(root.is_absolute() and root==root.resolve() and not root.is_symlink())
    guard=VolumeGuard(root,volume)
    guard.check_mount()  # Must precede mkdir, otherwise a disconnected disk gets a fallback directory.
    if not root.exists():
        require(root.parent.is_dir())
        root.mkdir(mode=0o700)
    private_root(root)
    marker=root/'.volume.json'
    if not marker.exists():
        atomic_bytes(marker,canonical({'format':1,'volume_id':volume['volume_id']}))
    guard.check()
    for name in ('.incomplete','systems','acks'):
        path=root/name
        path.mkdir(mode=0o700,exist_ok=True)
        private_root(path)
    sync_dir(root)


class LocalRepository:
    def __init__(self,settings):
        self.settings=settings
        self.root=Path(settings['root'])
        self.guard=VolumeGuard(self.root,settings['volume'])
        self.device=self.guard.check()
        for name in ('.incomplete','systems','acks'):
            private_root(self.root/name)
        self.db_path=self.root/'journal.sqlite'
        require(self.db_path.exists() or not any((self.root/'systems').iterdir()),'journal missing: offline reconciliation required')
        with self.db() as db:
            db.executescript('''PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS jobs(account TEXT,object_id TEXT,agent TEXT,system TEXT,sequence INTEGER,pub_hash TEXT,descriptor BLOB,publication BLOB,signature BLOB,pub_signature BLOB,size INTEGER,offset INTEGER,state TEXT,path TEXT,error TEXT,PRIMARY KEY(account,object_id),UNIQUE(agent,system,object_id),UNIQUE(agent,system,sequence));
''')

    def check(self):
        require(self.guard.check()==self.device,'storage device changed during operation')

    @contextmanager
    def db(self):
        self.check()
        connection=sqlite3.connect(self.db_path,timeout=10)
        connection.row_factory=sqlite3.Row
        connection.execute('PRAGMA synchronous=FULL')
        try:
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def event(self,event,account='',oid='',code='',offset=0):
        self.check()
        raw=canonical({'time':dt.datetime.now(dt.timezone.utc).isoformat(),'event':event,'account':account,'object_id':oid,'code':code,'offset':offset})
        fd=os.open(self.root/'events.log',os.O_APPEND|os.O_CREAT|os.O_WRONLY|os.O_NOFOLLOW,0o600)
        try:
            os.write(fd,raw)
        finally:
            os.close(fd)

    def admit(self,account,desc,pub,signature,pub_signature):
        import hashlib
        pub_hash=hashlib.sha256(canonical(pub)).hexdigest()
        oid=object_id(desc['object_id'])
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM jobs WHERE account=? AND object_id=?',(account,oid)).fetchone()
            if row:
                require(row['pub_hash']==pub_hash and row['descriptor']==canonical(desc) and row['signature']==signature and row['pub_signature']==pub_signature,'replay or object collision')
                return dict(row)
            used=db.execute('SELECT COALESCE(SUM(size+65536),0) FROM jobs').fetchone()[0]
            require(used+desc['payload_size']+65536<=self.settings['max_bytes'],'local repository quota exceeded')
            available=os.statvfs(self.root)
            require(available.f_bavail*available.f_frsize>=desc['payload_size']+self.settings['reserve_bytes']+65536,'local free space reserve')
            date=dt.datetime.fromisoformat(pub['created_at']).date().isoformat()
            relative=Path('systems')/identifier(desc['system_id'])/date/identifier(desc['agent_id'])/oid
            try:
                db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(account,oid,desc['agent_id'],desc['system_id'],pub['sequence'],pub_hash,canonical(desc),canonical(pub),signature,pub_signature,desc['payload_size'],0,'pending',str(relative),''))
            except sqlite3.IntegrityError as error:
                raise ValueError('replayed sequence or identity') from error
            return dict(db.execute('SELECT * FROM jobs WHERE account=? AND object_id=?',(account,oid)).fetchone())

    def staging(self,row):
        token=str(uuid.uuid5(uuid.NAMESPACE_URL,row['account']+'/'+row['object_id']))
        path=self.root/'.incomplete'/token
        path.mkdir(mode=0o700,exist_ok=True)
        private_root(path)
        return path

    def update(self,row,**values):
        require(set(values)<= {'offset','state','error'})
        with self.db() as db:
            db.execute('UPDATE jobs SET '+','.join(k+'=?' for k in values)+' WHERE account=? AND object_id=?',list(values.values())+[row['account'],row['object_id']])
        row.update(values)

    def verified_existing(self,row,validator):
        target=self.root/row['path']
        if target.exists():
            self.check()
            validator(target,row)
            sync_tree(target)
            sync_dir(target.parent)
            self.update(row,state='verified',offset=row['size'],error='')
            return target
        require(row['state']!='verified','verified object missing from local disk')
        return None

    def commit(self,row,stage,validator):
        self.check()
        validator(stage,row)
        target=self.root/row['path']
        directories=[]
        parent=target.parent
        while parent!=self.root:
            directories.append(parent)
            parent=parent.parent
        for directory in reversed(directories):
            self.check()
            directory.mkdir(mode=0o700,exist_ok=True)
            private_root(directory)
            sync_dir(directory.parent)
        self.check()
        publish(stage,target)
        self.update(row,state='verified',offset=row['size'],error='')
        self.event('stored_verified',row['account'],row['object_id'],offset=row['size'])
        return target

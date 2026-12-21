"""Generate bounded fictitious file data ONLY inside the lab's source volume."""
import argparse
import hashlib
import json
import os
from pathlib import Path

p=argparse.ArgumentParser()
p.add_argument('--mib',type=int,choices=(10,100,500,1024),required=True)
args=p.parse_args()
base=Path('/source/performance')/str(args.mib)
base.mkdir(parents=True,exist_ok=True,mode=0o700)
size=args.mib*1024**2
result={}
for name,length,kind in (('zeros.bin',size//2,'zero'),('text.txt',size//4,'text'),('binary.bin',size-size//2-size//4,'random')):
    path=base/name
    if not path.exists():
        with path.open('xb') as stream:
            for offset in range(0,length,1024**2):
                n=min(1024**2,length-offset)
                data=os.urandom(n) if kind=='random' else (b'\0'*n if kind=='zero' else (b'LAB fictional text\n'*(n//19+1))[:n])
                if len(data)<n:
                    data=(data*(n//len(data)+1))[:n]
                stream.write(data)
    assert path.stat().st_size==length
    path.chmod(0o600)
    os.chown(path,1000,1000)
    with path.open('rb') as stream:
        result[name]={'size':length,'sha256':hashlib.file_digest(stream,'sha256').hexdigest()}
for directory in (base,base.parent):
    os.chown(directory,1000,1000)
    directory.chmod(0o700)
print(json.dumps(result))

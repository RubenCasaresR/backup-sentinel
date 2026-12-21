#!/usr/bin/env python3
"""Pin the runtime dependency closure of the local FTPS/worker image."""
import importlib.metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

root=Path(__file__).resolve().parents[1]
resolved={}
def add(name):
    name=canonicalize_name(name)
    if name in resolved:
        return
    distribution=importlib.metadata.distribution(name)
    resolved[name]=distribution.version
    for text in distribution.requires or []:
        requirement=Requirement(text)
        if requirement.marker is None or requirement.marker.evaluate({'extra':''}):
            add(requirement.name)
for name in ('pyftpdlib','pyOpenSSL','cryptography','PyNaCl','pip'):
    add(name)
(root/'requirements-local.lock').write_text(''.join(name+'=='+version+'\n' for name,version in sorted(resolved.items())))
print('Pinned',len(resolved),'local runtime packages.')

#!/usr/bin/env python3
"""Extend only the project's private venv for the local FTPS laboratory."""
import os
from pathlib import Path
import subprocess
import sys

root=Path(__file__).resolve().parents[1]
os.environ['PIP_CACHE_DIR']=str(root/'.lab/cache/pip')
os.environ['XDG_CACHE_HOME']=str(root/'.lab/cache')
subprocess.run([sys.executable,'-m','pip','install','-r',str(root/'requirements-local.txt')],check=True)
lock=subprocess.check_output([sys.executable,'-m','pip','freeze']).decode()
(root/'.lab/phase21/requirements-resolved.txt').write_text(lock)

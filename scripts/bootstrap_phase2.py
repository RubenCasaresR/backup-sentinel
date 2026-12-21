#!/usr/bin/env python3
"""Install test dependencies ONLY inside .lab; no sudo or global configuration."""
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
os.umask(0o077)
lab = root / '.lab'
lab.mkdir(exist_ok=True, mode=0o700)
os.environ['PIP_CACHE_DIR'] = str(lab / 'cache/pip')
os.environ['XDG_CACHE_HOME'] = str(lab / 'cache')
venv = lab / 'venv'
if not (venv / 'bin/python').exists():
    subprocess.run([sys.executable, '-m', 'venv', str(venv)], check=True)
subprocess.run([str(venv / 'bin/python'), '-m', 'pip', 'install', 'pip==26.3'], check=True)
requirements = root / 'requirements-phase2.lock'
if not requirements.exists():
    requirements = root / 'requirements-phase2.txt'
subprocess.run([str(venv / 'bin/python'), '-m', 'pip', 'install', '-r', str(requirements)], check=True)
packages = lab / 'packages'
packages.mkdir(exist_ok=True, mode=0o700)
tools = lab / 'tools'
tools.mkdir(exist_ok=True, mode=0o700)
subprocess.run(['apt-get', 'download', 'age', 'shellcheck'], cwd=packages, check=True)
for package in packages.glob('*.deb'):
    subprocess.run(['dpkg-deb', '-x', str(package), str(tools)], check=True)
lock = subprocess.check_output([str(venv / 'bin/python'), '-m', 'pip', 'freeze']).decode()
(lab / 'requirements-phase2-resolved.txt').write_text(lock)
print('Project-only tools: .lab/venv/bin/python and .lab/tools/usr/bin/{age,shellcheck}.')

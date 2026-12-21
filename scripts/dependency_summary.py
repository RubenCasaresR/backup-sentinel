#!/usr/bin/env python3
"""Summarize the real audit without discarding or suppressing advisory results."""
import json
from pathlib import Path

root=Path(__file__).resolve().parents[1]
data=json.loads((root/'.lab/phase2/dependency-audit.json').read_text())
for item in data['dependencies']:
    if item.get('vulns'):
        print(json.dumps({'name':item['name'],'version':item['version'],'findings':[{'id':v['id'],'fix_versions':v['fix_versions']} for v in item['vulns']]}))
initial=root/'.lab/phase2/dependency-audit-initial.json'
if not initial.exists():
    initial.write_text(json.dumps(data,indent=2))

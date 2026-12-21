#!/usr/bin/env python3
"""Reuse retained fictitious source fixtures without deleting/copying historical data."""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
target=ROOT/'.lab/phase21/performance-fixtures'
report=ROOT/'.lab/phase2/performance.json'
if target.exists():
    print('Performance fixture root already prepared.')
elif report.exists():
    data=json.loads(report.read_text())
    roots={Path(r['source_retained']).parent.parent for r in data['results'] if r['status']=='PASS'}
    assert len(roots)==1
    source=roots.pop().resolve()
    assert source.is_relative_to(ROOT/'.lab')
    assert all((source/str(n)/'source').is_dir() for n in (10*1024**2,100*1024**2,500*1024**2,1024**3))
    target.symlink_to(source,target_is_directory=True)
    print('Reused prior source data read-only through a project-scoped Docker bind.')
else:
    raise SystemExit('No retained fixture set. Generate bounded fixtures before running performance.')

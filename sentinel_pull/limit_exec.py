"""Apply output/deadline limits in a fresh process, then exec an allowed tool."""
import os
import resource
import shutil
import signal
import sys

limit,seconds,tool,*arguments=sys.argv[1:]
if tool not in ('tar','mariadb-dump','gzip','age'):
    raise SystemExit(2)
binary=shutil.which(tool)
if binary is None:
    raise SystemExit(10)
resource.setrlimit(resource.RLIMIT_FSIZE,(int(limit),int(limit)))
signal.alarm(int(seconds))
os.execv(binary,[tool]+arguments)

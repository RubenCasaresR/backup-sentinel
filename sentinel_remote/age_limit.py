"""Apply POSIX limits in a fresh single-threaded process, then exec standard age."""
import os
import resource
import signal
import sys

limit, seconds, recipient = sys.argv[1:]
resource.setrlimit(resource.RLIMIT_FSIZE, (int(limit), int(limit)))
signal.alarm(int(seconds))
os.execvp('age', ['age', '-r', recipient])

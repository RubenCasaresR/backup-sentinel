"""Normalize only top-level dump DDL headers, preserving SQL strings/routine bodies."""
import re

DEFINER = re.compile(rb'DEFINER=`(?:``|[^`])*`@`(?:``|[^`])*`')
HEADERS = (b'CREATE DEFINER=', b'/*!50013 DEFINER=', b'/*!50017 DEFINER=',
           b'/*!50117 DEFINER=', b'/*!50003 CREATE*/ /*!50017 DEFINER=',
           b'/*!50106 CREATE*/ /*!50117 DEFINER=')


def normalize(source, destination):
    delimiter, quote, block, active = b';', None, False, False
    for line in source:
        if quote is None and not block and not active:
            directive = re.fullmatch(rb'DELIMITER ([^\s]{1,16})\r?\n?', line)
            if directive:
                delimiter = directive[1]
                destination.write(line)
                continue
            if line.startswith(HEADERS):
                line = DEFINER.sub(b'DEFINER=CURRENT_USER', line, count=1)
        i = 0
        while i < len(line):
            c = line[i:i+1]
            if block:
                if line[i:i+2] == b'*/':
                    block = False
                    i += 2
                else:
                    i += 1
            elif quote:
                if c == b'\\':
                    i += 2
                elif c == quote:
                    if line[i+1:i+2] == quote:
                        i += 2
                    else:
                        quote = None
                        i += 1
                else:
                    i += 1
            elif line[i:i+2] == b'/*':
                block = True
                i += 2
            elif c == b'#' or (line[i:i+2] == b'--' and line[i+2:i+3] in (b' ', b'\t', b'\n')):
                break
            elif line[i:i+len(delimiter)] == delimiter:
                active = False
                i += len(delimiter)
            elif c in (b"'", b'"', b'`'):
                quote = c
                active = True
                i += 1
            else:
                if not c.isspace():
                    active = True
                i += 1
        destination.write(line)
    if quote or block or active:
        raise ValueError('incomplete SQL stream')

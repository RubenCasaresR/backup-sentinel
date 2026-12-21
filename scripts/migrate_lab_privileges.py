#!/usr/bin/env python3
"""LAB ONLY: reduce routine metadata privileges on the existing dedicated account."""
import subprocess

prefix=['docker','compose','-p','backup-sentinel-lab','exec','-T','source-db','mariadb','--defaults-file=/run/secrets/root_client','-N','-B','-e']
version=subprocess.check_output(prefix+['SELECT VERSION();']).decode().strip()
print('Laboratory server version:',version)
# This is independent from the mariadb-dump CLIENT version. No global fallback.
subprocess.run(prefix+["GRANT SHOW CREATE ROUTINE ON demo.* TO 'sentinel_backup'@'%';"],check=True)
grants=subprocess.check_output(prefix+["SHOW GRANTS FOR 'sentinel_backup'@'%';"]).decode()
if 'mysql`.`proc' in grants or 'mysql.proc' in grants:
    subprocess.run(prefix+["REVOKE SELECT ON mysql.proc FROM 'sentinel_backup'@'%';"],check=True)
print('Scoped SHOW CREATE ROUTINE applied; no global privilege granted.')

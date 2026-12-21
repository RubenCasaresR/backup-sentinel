"""Deterministic, entirely fictitious hosting fixture. Only project volumes."""
import os
from pathlib import Path

root = Path('/source')
fixtures = {
    'public_html/index.html': b'<html>Backup Sentinel fictitious lab</html>\n',
    'public_html/index.php': b'<?php echo "fictional"; ?>\n',
    'public_html/css/style.css': b'body { color: navy; }\n',
    'public_html/js/app.js': b'console.log("lab");\n',
    'public_html/.htaccess': b'Deny from all\n',
    'public_html/.env': b'LAB_TOKEN=exclusively-fictional\n',
    'public_html/images/image.png': b'\x89PNG\r\n\x1a\n' + bytes(range(256)),
    'public_html/space & $quote\' ñ.txt': b'special filename\n',
    'public_html/empty': b'',
    'public_html/cache/skip.txt': b'excluded cache\n',
    'private/data.bin': bytes(range(256)) * 128,
    'private/secret.txt': b'private fictional data\n',
}
for name, data in fixtures.items():
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    p.chmod(0o600 if name.startswith('private/') else 0o640)
link = root / 'public_html/local-link'
if not link.is_symlink():
    link.symlink_to('index.html')
for base in ('/source',):
    for directory, dirs, files in os.walk(base):
        os.chown(directory, 1000, 1000)
        os.chmod(directory, 0o700)
        for name in files:
            os.lchown(os.path.join(directory, name), 1000, 1000)
for base in ('/backups', '/restore', '/remote-decoded', '/remote-restore'):
    if Path(base).exists():
        os.chown(base, 1000, 1000)
        os.chmod(base, 0o700)

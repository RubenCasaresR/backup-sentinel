"""POSIX durable ciphertext repository; not an immutable enterprise vault."""
from pathlib import Path

from sentinel_core.durable import publish, sync_dir
from sentinel_remote.common import private_root
from storage.contracts import ObjectKey


class LocalCipherRepository:
    def __init__(self, root):
        self.root = private_root(root)

    def locate(self, key: ObjectKey) -> str:
        return str(self.root / key.agent / key.system / key.object)

    def publish_verified(self, staged_directory: Path, key: ObjectKey) -> str:
        target = Path(self.locate(key))
        for directory in (target.parent.parent, target.parent):
            directory.mkdir(mode=0o700, exist_ok=True)
            private_root(directory)
            sync_dir(directory.parent)
        publish(staged_directory, target)
        return str(target)

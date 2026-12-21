"""Object repository contract independent from HTTP, request credentials and sessions."""
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from sentinel_remote.common import identifier, object_id


@dataclass(frozen=True)
class ObjectKey:
    agent: str
    system: str
    object: str

    def __post_init__(self):
        identifier(self.agent)
        identifier(self.system)
        object_id(self.object)


class CipherRepository(Protocol):
    def publish_verified(self, staged_directory: Path, key: ObjectKey) -> str:
        """Publish once; return opaque locator, never overwrite an object."""
        ...

    def locate(self, key: ObjectKey) -> str:
        """Return opaque locator. Cloud adapters may return a URI instead of a path."""
        ...

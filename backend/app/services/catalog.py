"""Read services for agents, artifacts and storage locations."""
from backend.app.core.errors import not_found
from backend.app.repositories.admin import (
    AgentRepository,
    BackupArtifactRepository,
    StorageLocationRepository,
)
from backend.app.services.common import page


class AgentService:
    def __init__(self, session):
        self.repository = AgentRepository(session)

    def list(self, params, account_id=None, status=None):
        items, total = self.repository.list(params, account_id, status)
        return page(items, total, params)

    def get(self, agent_id):
        agent = self.repository.get(agent_id)
        if agent is None:
            raise not_found('agent')
        return agent


class ArtifactService:
    def __init__(self, session):
        self.repository = BackupArtifactRepository(session)

    def list(self, params, system_id=None, verification_status=None, authenticity_status=None, encryption_status=None):
        items, total = self.repository.list(params, system_id, verification_status, authenticity_status, encryption_status)
        return page(items, total, params)

    def get(self, artifact_id):
        artifact = self.repository.get(artifact_id)
        if artifact is None:
            raise not_found('backup artifact')
        return artifact


class StorageService:
    def __init__(self, session):
        self.repository = StorageLocationRepository(session)

    def list(self, params, storage_type=None, status=None, is_primary=None):
        items, total = self.repository.list(params, storage_type, status, is_primary)
        return page(items, total, params)

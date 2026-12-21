"""Phase 7.3.3 regressions: terminal restore simulations and permissions."""
import uuid

from backend.app.services.demo import demo_id


def _completed_restoration(client):
    response = client.get(f"/api/v1/restorations/{demo_id('restore:sede-demo')}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['status'] == 'COMPLETED'
    return body


def test_phase733_completed_restore_rejects_resimulation_and_requires_new_request(seeded_client):
    before = _completed_restoration(seeded_client)
    total_before = seeded_client.get('/api/v1/restorations', params={'page_size': 100}).json()['total']

    conflict = seeded_client.post(
        f"/api/v1/restorations/{before['id']}/simulate",
        json={'scenario': 'success'},
    )
    assert conflict.status_code == 409, conflict.text
    body = conflict.json()['error']
    assert body['code'] == 'restore_finished'
    assert body['message'] == 'The restore request is already in a terminal state'

    after = _completed_restoration(seeded_client)
    assert after == before
    assert seeded_client.get('/api/v1/restorations', params={'page_size': 100}).json()['total'] == total_before

    created = seeded_client.post('/api/v1/restorations', json={
        'backup_artifact_id': before['backup_artifact_id'],
        'authorized_destination': 'restore/phase733-new-request',
    })
    assert created.status_code == 201, created.text
    new_request = created.json()
    assert new_request['id'] != before['id']
    assert new_request['status'] == 'REQUESTED'

    simulated = seeded_client.post(
        f"/api/v1/restorations/{new_request['id']}/simulate",
        json={'scenario': 'success'},
    )
    assert simulated.status_code == 200, simulated.text
    assert simulated.json()['request']['status'] == 'COMPLETED'
    assert _completed_restoration(seeded_client) == before
    assert seeded_client.get('/api/v1/restorations', params={'page_size': 100}).json()['total'] == total_before + 1


def test_phase733_failed_restore_is_terminal_and_keeps_its_result(seeded_client):
    artifact_id = _completed_restoration(seeded_client)['backup_artifact_id']
    created = seeded_client.post('/api/v1/restorations', json={
        'backup_artifact_id': artifact_id,
        'authorized_destination': 'restore/phase733-failed',
    })
    assert created.status_code == 201, created.text
    restore_id = created.json()['id']

    failed = seeded_client.post(f'/api/v1/restorations/{restore_id}/simulate', json={'scenario': 'failure'})
    assert failed.status_code == 200, failed.text
    failed_request = failed.json()['request']
    assert failed_request['status'] == 'FAILED'

    conflict = seeded_client.post(f'/api/v1/restorations/{restore_id}/simulate', json={'scenario': 'success'})
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()['error']['code'] == 'restore_finished'

    stored = seeded_client.get(f'/api/v1/restorations/{restore_id}')
    assert stored.status_code == 200
    assert stored.json() == failed_request


def test_phase733_simulation_requires_permission_and_allows_operator(
    viewer_client, auditor_client, seeded_client, operator_client,
):
    missing_id = str(uuid.uuid4())
    for denied_client in (viewer_client, auditor_client):
        denied = denied_client.post(f'/api/v1/restorations/{missing_id}/simulate', json={'scenario': 'success'})
        assert denied.status_code == 403, denied.text
        assert denied.json()['error']['code'] == 'forbidden'

    completed = seeded_client.get(f"/api/v1/restorations/{demo_id('restore:sede-demo')}")
    assert completed.status_code == 200, completed.text
    authorized = operator_client.post(
        f"/api/v1/restorations/{completed.json()['id']}/simulate",
        json={'scenario': 'success'},
    )
    assert authorized.status_code == 409, authorized.text
    assert authorized.json()['error']['code'] == 'restore_finished'

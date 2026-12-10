import pytest
from tests.conftest import auth
from tests.m8_async_team.test_t15_t07 import _team, _upload


@pytest.mark.parametrize("operation", ["move", "copy"])
def test_team_root_destination(api, make_user, operation):
    owner = make_user("rootowner")
    team = _team(api, owner)
    folder = api.post('/api/folders', params={'space_id': team['id']},
                      json={'parent_id': 0, 'name': 'source'}, headers=auth(owner)).json()['data']
    item = _upload(api, owner, b'team-root-check', 'root.txt', team['id'])
    # 先放入团队子目录，再移动/复制回团队根目录。
    result = api.post('/api/files/move', params={'space_id': team['id']},
                      json={'file_ids': [item['id']], 'target_folder_id': folder['id']}, headers=auth(owner))
    assert result.json()['data']['results'][0]['ok']
    response = api.post(f'/api/files/{operation}', params={'space_id': team['id']},
                        json={'file_ids': [item['id']], 'target_folder_id': 0}, headers=auth(owner))
    assert response.json()['data']['results'][0]['ok']
    root = api.get('/api/folders/0/children', params={'space_id': team['id']}, headers=auth(owner)).json()['data']['items']
    assert any(row['name'] == 'root.txt' for row in root)
    personal = api.get('/api/folders/0/children', headers=auth(owner)).json()['data']['items']
    assert personal == []


@pytest.mark.parametrize("operation", ["move", "copy"])
def test_destination_membership_and_space_mismatch(api, make_user, operation):
    owner, outsider = make_user('destowner'), make_user('outsider')
    team = _team(api, owner)
    folder = api.post('/api/folders', params={'space_id': team['id']},
                      json={'parent_id': 0, 'name': 'private'}, headers=auth(owner)).json()['data']
    item = _upload(api, outsider, b'private-check', 'private.txt')
    denied = api.post(f'/api/files/{operation}', params={'space_id': team['id']},
                      json={'file_ids': [item['id']], 'target_folder_id': 0}, headers=auth(outsider))
    assert denied.status_code == 404
    api.post(f"/api/spaces/{team['id']}/members", headers=auth(owner),
             json={'username': 'outsider', 'role': 'VIEWER'})
    readonly = api.post(f'/api/files/{operation}', params={'space_id': team['id']},
                        json={'file_ids': [item['id']], 'target_folder_id': 0}, headers=auth(outsider))
    assert readonly.status_code == 403
    other = _team(api, owner, 'other')
    mismatch = api.post(f'/api/files/{operation}', params={'space_id': other['id']},
                        json={'file_ids': [item['id']], 'target_folder_id': folder['id']}, headers=auth(owner))
    assert mismatch.status_code == 404

import pytest
from app import app

@pytest.fixture
def client():
    app.config['TESTING'] = True
    app.config['SECRET_KEY'] = 'test'
    with app.test_client() as client:
        yield client

def test_index_route(client):
    rv = client.get('/')
    assert rv.status_code == 200
    assert b'Upload' in rv.data or b'upload' in rv.data

def test_select_mode_redirect(client):
    # Should redirect if no model image
    rv = client.get('/select_mode')
    assert rv.status_code == 302

def test_upload_garments_redirect(client):
    # Should redirect if no model image
    rv = client.get('/upload_garments?mode=separate')
    assert rv.status_code == 302

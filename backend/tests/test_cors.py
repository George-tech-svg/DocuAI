from fastapi.testclient import TestClient

from app.main import app


def test_vercel_chat_preflight_is_allowed():
    client = TestClient(app)
    response = client.options(
        '/api/v1/chat',
        headers={
            'Origin': 'https://docuai-ljxe.vercel.app',
            'Access-Control-Request-Method': 'POST',
            'Access-Control-Request-Headers': 'authorization,content-type',
        },
    )

    assert response.status_code == 200
    assert response.headers['access-control-allow-origin'] == 'https://docuai-ljxe.vercel.app'
    assert 'POST' in response.headers['access-control-allow-methods']


def test_health_has_cors_header_for_vercel():
    response = TestClient(app).get(
        '/api/v1/health', headers={'Origin': 'https://docuai-ljxe.vercel.app'}
    )

    assert response.status_code == 200
    assert response.headers['access-control-allow-origin'] == 'https://docuai-ljxe.vercel.app'


def test_production_domain_can_upload_and_chat_preflight():
    client = TestClient(app)
    origin = 'https://docuai-ljxe.vercel.app'
    response = client.options(
        '/api/v1/knowledge-bases/example/documents',
        headers={
            'Origin': origin,
            'Access-Control-Request-Method': 'POST',
            'Access-Control-Request-Headers': 'authorization,content-type',
        },
    )

    assert response.status_code == 200
    assert response.headers['access-control-allow-origin'] == origin
    assert 'POST' in response.headers['access-control-allow-methods']

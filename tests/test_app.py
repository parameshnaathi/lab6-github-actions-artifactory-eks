import json

from app.app import build_response


def test_health_endpoint():

    status, content_type, body = build_response(
        "/health"
    )

    assert status == 200

    assert content_type == "text/plain"

    assert body == b"healthy"


def test_root_endpoint():

    status, content_type, body = build_response(
        "/",
        hostname="test-pod",
        version="100"
    )

    assert status == 200

    assert content_type == "application/json"

    response = json.loads(
        body.decode()
    )

    assert response["application"] == "arrise-cicd"

    assert response["hostname"] == "test-pod"

    assert response["version"] == "100"


def test_unknown_endpoint():

    status, content_type, body = build_response(
        "/does-not-exist"
    )

    assert status == 404

    assert body == b"not found"
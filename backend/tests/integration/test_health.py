from fastapi.testclient import TestClient

from app.main import app


def test_health():
    # Dev D02: gọi thật qua ASGI để bắt lỗi đường dẫn, mã HTTP và phản hồi JSON.
    with TestClient(app) as client:
        response = client.get("/v1/health")
    assert response.status_code == 200
    assert response.json() == {"ready": True}

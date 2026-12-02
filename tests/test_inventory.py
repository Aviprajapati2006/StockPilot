from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health_endpoint():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "healthy", "database": "connected"}


def test_prevent_over_transfer():
    res = client.post(
        "/api/v1/stock/transfer",
        json={
            "from_warehouse_id": 1,
            "to_warehouse_id": 2,
            "product_id": 1,
            "quantity": 9999999,
        },
    )
    assert res.status_code == 400
    assert "Insufficient stock" in res.json()["detail"]


def test_analytics_endpoints_return_data():
    for endpoint in ("/api/v1/analytics/abc-xyz", "/api/v1/analytics/supplier-sla", "/api/v1/analytics/reorder-recommendations"):
        res = client.get(endpoint)
        assert res.status_code == 200
        assert isinstance(res.json(), list)
        assert len(res.json()) > 0
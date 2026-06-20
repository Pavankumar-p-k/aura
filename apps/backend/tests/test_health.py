import pytest
from fastapi.testclient import TestClient
from apps.backend.main import app
from apps.backend.config import settings

client = TestClient(app)

def test_health_endpoint():
    """Verify that the health endpoint returns the expected structure."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    
    assert "status" in data
    assert "version" in data
    assert "services" in data
    
    services = data["services"]
    assert "postgres" in services
    assert "qdrant" in services
    assert "redis" in services
    assert "ollama" in services

def test_config_loading():
    """Verify that settings are loaded correctly."""
    assert settings.VERSION == "1.0.0"
    assert "postgresql" in settings.DATABASE_URL
    assert "http" in settings.QDRANT_URL
    assert "redis" in settings.REDIS_URL

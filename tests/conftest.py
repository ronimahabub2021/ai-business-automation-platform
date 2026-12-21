import os
import tempfile

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["ADMIN_API_KEY"] = "test-admin-key"

import pytest
from fastapi.testclient import TestClient

from app.main import app

ADMIN = {"X-API-Key": "test-admin-key"}


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c

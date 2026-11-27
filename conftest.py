"""Pytest configuration for URLShot.

The storage layer reads ``URLSHOT_DB`` at import time, so this conftest sets
the environment variable to a temporary file *before* ``app.main`` is first
imported. All tests then share one throwaway database for the whole session.
"""

import os

import pytest


@pytest.fixture(scope="session")
def test_db_path(tmp_path_factory):
    return tmp_path_factory.mktemp("urlshot-data") / "test-urlshot.db"


@pytest.fixture(scope="session")
def client(test_db_path):
    os.environ["URLSHOT_DB"] = str(test_db_path)
    # Imported only after the environment variable is in place.
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as test_client:  # entering the context runs lifespan
        yield test_client


@pytest.fixture(scope="session")
def db(client):
    # Imported after the environment variable is in place.
    from app import db as db_module

    return db_module

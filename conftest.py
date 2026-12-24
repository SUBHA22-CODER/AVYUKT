"""Runs every storage and API test on both databases.

PostgreSQL comes from compose.test.yml, or from AVYUKT_TEST_DATABASE. Without it
those tests are skipped with a reason, unless AVYUKT_REQUIRE_POSTGRES is set.
"""

import os
import uuid

import pytest

SERVER = os.environ.get(
    "AVYUKT_TEST_DATABASE", "postgresql://test:test@127.0.0.1:55432/test")


@pytest.fixture(scope="session")
def postgres_url():
    """A new, migrated database for this test run, removed afterwards."""
    import psycopg

    from avyukt_backend.database import upgrade
    try:
        server = psycopg.connect(SERVER, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        if os.environ.get("AVYUKT_REQUIRE_POSTGRES"):
            raise
        pytest.skip("no test database: docker compose -f compose.test.yml up -d --wait")
    name = f"avyukt_{uuid.uuid4().hex[:12]}"
    server.execute(f"CREATE DATABASE {name}")
    url = SERVER.rsplit("/", 1)[0] + "/" + name
    try:
        upgrade(url)
        yield url
    finally:
        server.execute(f"DROP DATABASE {name} WITH (FORCE)")
        server.close()


@pytest.fixture
def empty_postgres(postgres_url):
    import psycopg
    with psycopg.connect(postgres_url, autocommit=True) as db:
        db.execute("TRUNCATE hazard_events, event_history, nodes, node_keys")
    return postgres_url


@pytest.fixture(params=["sqlite", "postgres"])
def database(request, tmp_path):
    if request.param == "sqlite":
        return str(tmp_path / "t.db")
    return request.getfixturevalue("empty_postgres")

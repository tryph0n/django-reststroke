import pytest
from django.db import connection


@pytest.mark.django_db
def test_database_is_postgresql():
    # The concurrency tests need PostgreSQL.
    assert connection.vendor == "postgresql"

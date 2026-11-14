import pytest
from django.db import connection


@pytest.mark.django_db
def test_database_is_postgresql():
    # The concurrency tests prove nothing on another database.
    assert connection.vendor == "postgresql"

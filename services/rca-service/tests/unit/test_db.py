import pytest

from rca.core.db import async_url, create_engine


@pytest.mark.parametrize("scheme", ["postgresql", "postgres"])
def test_plain_postgres_url_is_rewritten_to_asyncpg(scheme):
    assert (
        async_url(f"{scheme}://u:p%40ss@db:5432/twin")
        == "postgresql+asyncpg://u:p%40ss@db:5432/twin"
    )


def test_asyncpg_url_is_kept():
    assert async_url("postgresql+asyncpg://u:p@db/twin") == "postgresql+asyncpg://u:p@db/twin"


def test_sslmode_becomes_the_asyncpg_ssl_option():
    # Hosted Postgres URLs end in ?sslmode=require, which asyncpg does not accept as a keyword.
    assert (
        async_url("postgresql://u:p@db:5432/x?sslmode=require")
        == "postgresql+asyncpg://u:p@db:5432/x?ssl=require"
    )


def test_engine_uses_asyncpg_and_pre_ping():
    engine = create_engine("postgresql://u:p@db/twin")
    assert engine.dialect.driver == "asyncpg"
    assert engine.pool._pre_ping is True

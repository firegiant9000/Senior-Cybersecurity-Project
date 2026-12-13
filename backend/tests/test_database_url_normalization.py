"""Tests for Settings._normalize_database_url (host-provided postgres:// URLs)."""

import pytest

ASYNC = "postgresql+asyncpg://"
REST = "user:pass@db.example.invalid:5432/app"


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch):
    # Keep ambient values from leaking into Settings.
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("FIREBASE_AUTH_EMULATOR_HOST", raising=False)


def _database_url(url: str) -> str:
    from app.core.config import Settings

    settings = Settings(
        _env_file=None,
        APP_ENV="development",
        CORS_ORIGINS=[],
        DATABASE_URL=url,
    )
    return settings.DATABASE_URL


@pytest.mark.parametrize("scheme", ["postgres://", "postgresql://"])
def test_plain_postgres_schemes_become_asyncpg(scheme):
    assert _database_url(scheme + REST) == ASYNC + REST


def test_asyncpg_url_is_unchanged():
    assert _database_url(ASYNC + REST) == ASYNC + REST


def test_only_the_scheme_prefix_is_replaced():
    url = "postgres://user:pass@db.example.invalid:5432/app?note=postgres://x"
    assert _database_url(url) == ASYNC + "user:pass@db.example.invalid:5432/app?note=postgres://x"


def test_later_postgresql_occurrence_is_kept():
    url = "postgresql://user:pass@db.example.invalid:5432/postgresql://app"
    assert _database_url(url) == ASYNC + "user:pass@db.example.invalid:5432/postgresql://app"


def test_other_driver_is_left_alone():
    url = "postgresql+psycopg://" + REST
    assert _database_url(url) == url

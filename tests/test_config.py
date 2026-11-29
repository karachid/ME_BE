import importlib

import pytest

import config


@pytest.fixture()
def reload_config(monkeypatch):
    """Re-read config.py with a given environment (and without any .env file)."""
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)

    def _reload(**env):
        for name in (
            "DATABASE_URL", "SECRET_KEY", "UPLOAD_DIR", "MEDIA_BASE_URL",
            "MAX_UPLOAD_MB", "VIEW_FLUSH_SECONDS", "ALLOW_FILLDB", "IMAGE_FETCH_ALLOW_PRIVATE", "APP_ENV",
        ):
            monkeypatch.delenv(name, raising=False)
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        return importlib.reload(config)

    yield _reload
    # Put the real environment back FIRST, then re-read the config, so the other tests
    # see the settings they expect (not the last variation tried here).
    monkeypatch.undo()
    importlib.reload(config)


def test_defaults_are_safe(reload_config):
    cfg = reload_config()
    assert cfg.DB_URL == "sqlite:///menu.db"
    assert cfg.SECRET_KEY is None
    assert cfg.ALLOW_FILLDB is False and cfg.IMAGE_FETCH_ALLOW_PRIVATE is False
    assert cfg.MEDIA_BASE_URL == "/media" and cfg.MAX_UPLOAD_MB == 10 and cfg.VIEW_FLUSH_SECONDS == 10


def test_empty_values_from_env_example_count_as_unset(reload_config):
    """`.env.example` ships lines like `DATABASE_URL=`: they must not break the app."""
    cfg = reload_config(
        DATABASE_URL="", SECRET_KEY="", UPLOAD_DIR="", MEDIA_BASE_URL="",
        MAX_UPLOAD_MB="", VIEW_FLUSH_SECONDS="", ALLOW_FILLDB="", IMAGE_FETCH_ALLOW_PRIVATE="",
    )
    assert cfg.DB_URL == "sqlite:///menu.db"
    assert cfg.SECRET_KEY is None and cfg.UPLOAD_DIR is None
    assert cfg.MEDIA_BASE_URL == "/media" and cfg.MAX_UPLOAD_MB == 10 and cfg.VIEW_FLUSH_SECONDS == 10


def test_postgres_scheme_from_hosting_platforms_is_fixed(reload_config):
    assert reload_config(DATABASE_URL="postgres://u:p@h:5432/db").DB_URL == "postgresql://u:p@h:5432/db"
    assert reload_config(DATABASE_URL="postgresql://u:p@h:5432/db").DB_URL == "postgresql://u:p@h:5432/db"


def test_dangerous_switches_need_exactly_1(reload_config):
    assert reload_config(ALLOW_FILLDB="1").ALLOW_FILLDB is True
    for value in ("0", "true", "yes", "on"):
        assert reload_config(ALLOW_FILLDB=value).ALLOW_FILLDB is False
        assert reload_config(IMAGE_FETCH_ALLOW_PRIVATE=value).IMAGE_FETCH_ALLOW_PRIVATE is False


def test_app_refuses_to_start_in_production_without_a_secret(reload_config, monkeypatch):
    from app import create_app

    reload_config(DATABASE_URL="postgresql://u:p@localhost/db")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app({"SQLALCHEMY_DATABASE_URI": "postgresql://u:p@localhost/db", "SECRET_KEY": None})


def test_production_mode_never_uses_the_insecure_dev_key_even_with_sqlite(reload_config):
    from app import create_app

    reload_config(APP_ENV="production")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app({"SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": None, "APP_ENV": "production"})


def test_development_mode_still_allows_the_dev_key_on_local_sqlite():
    from app import create_app

    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": None, "APP_ENV": "development"})
    assert app.config["SECRET_KEY"]  # fell back to the development key

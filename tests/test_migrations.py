"""Schema migrations (Alembic).

These run on SQLite by default and on real PostgreSQL when TEST_DATABASE_URL is set (CI does
this), each in its own throw-away database so they never touch the data of other tests.
"""

import os
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from flask_migrate import downgrade, upgrade

from app import create_app
from models import Category, Item, Restaurant, Subcategory
from models.db import db

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"
EXPECTED_TABLES = {
    "restaurants", "categories", "subcategories", "items",
    "owners", "audit_logs", "menu_views",
}
ADMIN_URL = os.environ.get("TEST_DATABASE_URL")  # set => run against PostgreSQL


@pytest.fixture()
def database_url(tmp_path):
    """A brand-new empty database, removed afterwards."""
    if not ADMIN_URL:
        yield f"sqlite:///{tmp_path / 'migration-test.db'}"
        return

    import psycopg2

    name = f"migtest_{uuid.uuid4().hex[:12]}"
    admin = psycopg2.connect(ADMIN_URL)
    admin.autocommit = True
    admin.cursor().execute(f'CREATE DATABASE "{name}"')
    base, _, _ = ADMIN_URL.rpartition("/")
    try:
        yield f"{base}/{name}"
    finally:
        cur = admin.cursor()
        cur.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s", (name,)
        )
        cur.execute(f'DROP DATABASE IF EXISTS "{name}"')
        admin.close()


@pytest.fixture()
def migration_app(database_url, tmp_path):
    app = create_app(
        {
            "SQLALCHEMY_DATABASE_URI": database_url,
            "UPLOAD_DIR": str(tmp_path / "uploads"),
            "VIEW_FLUSH_SECONDS": 0,
        }
    )
    with app.app_context():
        yield app
        db.session.remove()
        db.engine.dispose()


def table_names():
    return set(sa.inspect(db.engine).get_table_names()) - {"alembic_version"}


def column_names(table):
    return {c["name"] for c in sa.inspect(db.engine).get_columns(table)}


def current_version():
    with db.engine.connect() as conn:
        return conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar()


def drift():
    """Differences between the models and what the migrations built (must be none)."""
    with db.engine.connect() as conn:
        context = MigrationContext.configure(conn, opts={"compare_type": True})
        return compare_metadata(context, db.metadata)


def head_revision():
    return ScriptDirectory(str(MIGRATIONS)).get_current_head()


# ---------- the migration history itself ----------


def test_there_is_exactly_one_head():
    """Two heads means two branches of history: someone forgot to merge or rebase."""
    assert len(ScriptDirectory(str(MIGRATIONS)).get_heads()) == 1


def test_app_does_not_create_tables_by_itself(migration_app):
    """The schema only ever changes through migrations (`flask db upgrade`)."""
    assert table_names() == set()


# ---------- a new database ----------


def test_a_new_database_builds_from_migrations_alone(migration_app):
    upgrade(directory=str(MIGRATIONS))
    assert table_names() == EXPECTED_TABLES
    assert current_version() == head_revision()


def test_migrations_and_models_agree_no_drift(migration_app):
    """If this fails, a model changed without a migration: run `flask db migrate`."""
    upgrade(directory=str(MIGRATIONS))
    assert drift() == []


def test_upgrading_twice_is_harmless(migration_app):
    upgrade(directory=str(MIGRATIONS))
    upgrade(directory=str(MIGRATIONS))
    assert current_version() == head_revision() and drift() == []


def test_downgrade_to_nothing_and_back(migration_app):
    upgrade(directory=str(MIGRATIONS))
    downgrade(directory=str(MIGRATIONS), revision="base")
    assert table_names() == set()
    upgrade(directory=str(MIGRATIONS))
    assert table_names() == EXPECTED_TABLES and drift() == []


def test_the_built_schema_really_works(migration_app):
    """Not just the right shape: the app can store and read data in it."""
    upgrade(directory=str(MIGRATIONS))
    resto = Restaurant(name="Café Atlas")
    db.session.add(resto)
    db.session.flush()
    cat = Category(name="Boissons", restaurant_id=resto.id)
    db.session.add(cat)
    db.session.flush()
    sub = Subcategory(name="Cafés", category_id=cat.id)
    db.session.add(sub)
    db.session.flush()
    db.session.add(Item(name="Espresso", price=18.5, subcategory_id=sub.id, discount_type="percent", discount_value=10))
    db.session.commit()

    item = db.session.query(Item).one()
    assert item.is_available is True and item.final_price() == 16.65
    assert item.to_dict()["category_name"] == "Boissons"


# ---------- databases created before migrations existed ----------


def test_a_database_made_by_the_old_create_on_startup_code_is_adopted(migration_app):
    """Current schema, built the old way (no alembic_version), with real rows in it."""
    db.create_all()
    resto = Restaurant(name="Existing")
    db.session.add(resto)
    db.session.commit()
    assert "alembic_version" not in sa.inspect(db.engine).get_table_names()

    upgrade(directory=str(MIGRATIONS))  # must not fail with "table already exists"

    assert current_version() == head_revision()
    assert db.session.query(Restaurant).one().name == "Existing"  # data untouched
    assert drift() == []


def test_a_very_old_items_table_gets_its_missing_columns_and_keeps_its_rows(migration_app):
    """The first version of the app had no photos, discounts or sort order."""
    old = sa.MetaData()
    sa.Table("restaurants", old, sa.Column("id", sa.Integer, primary_key=True), sa.Column("name", sa.String, nullable=False))
    sa.Table("categories", old, sa.Column("id", sa.Integer, primary_key=True), sa.Column("name", sa.String, nullable=False),
             sa.Column("restaurant_id", sa.Integer, sa.ForeignKey("restaurants.id"), nullable=False))
    sa.Table("subcategories", old, sa.Column("id", sa.Integer, primary_key=True), sa.Column("name", sa.String, nullable=False),
             sa.Column("category_id", sa.Integer, sa.ForeignKey("categories.id"), nullable=False))
    sa.Table("items", old, sa.Column("id", sa.Integer, primary_key=True), sa.Column("name", sa.String, nullable=False),
             sa.Column("description", sa.String), sa.Column("price", sa.Float),
             sa.Column("is_available", sa.Boolean, nullable=False),
             sa.Column("subcategory_id", sa.Integer, sa.ForeignKey("subcategories.id"), nullable=False))
    old.create_all(db.engine)
    with db.engine.begin() as conn:
        conn.execute(sa.text("INSERT INTO restaurants (id, name) VALUES (1, 'Old')"))
        conn.execute(sa.text("INSERT INTO categories (id, name, restaurant_id) VALUES (1, 'Cat', 1)"))
        conn.execute(sa.text("INSERT INTO subcategories (id, name, category_id) VALUES (1, 'Sub', 1)"))
        conn.execute(sa.text("INSERT INTO items (id, name, price, is_available, subcategory_id) VALUES (1, 'Old item', 12.5, true, 1)"))
    assert "image_key" not in column_names("items")

    upgrade(directory=str(MIGRATIONS))

    assert {"image_url", "image_key", "sort_order", "discount_type", "discount_value",
            "discount_starts_at", "discount_ends_at"} <= column_names("items")
    assert table_names() == EXPECTED_TABLES  # owners / audit_logs / menu_views were added
    item = db.session.query(Item).one()
    assert (item.name, item.price, item.image_key, item.discount_type) == ("Old item", 12.5, None, None)
    assert item.final_price() == 12.5
    assert drift() == []


@pytest.mark.skipif(not ADMIN_URL, reason="needs PostgreSQL (advisory locks)")
def test_servers_starting_together_do_not_clash(database_url, tmp_path):
    """Several containers booting at the same moment all run `flask db upgrade`.

    Real separate processes: Alembic keeps process-wide state, so threads would not be a
    faithful test of what happens in production.
    """
    import subprocess
    import sys

    env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "SECRET_KEY": "test-secret",
        "UPLOAD_DIR": str(tmp_path / "uploads"),
        "APP_ENV": "development",
    }
    processes = [
        subprocess.Popen(
            [sys.executable, "-m", "flask", "--app", "app", "db", "upgrade"],
            cwd=str(MIGRATIONS.parent),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for _ in range(4)
    ]
    outputs = [process.communicate(timeout=120)[0] for process in processes]
    codes = [process.returncode for process in processes]
    assert codes == [0, 0, 0, 0], " | ".join(outputs)

    engine = sa.create_engine(database_url)
    try:
        inspector = sa.inspect(engine)
        assert set(inspector.get_table_names()) - {"alembic_version"} == EXPECTED_TABLES
        with engine.connect() as conn:
            versions = conn.execute(sa.text("SELECT version_num FROM alembic_version")).fetchall()
        assert versions == [(head_revision(),)]  # exactly one row, at the latest version
    finally:
        engine.dispose()


def test_old_owner_email_uniqueness_is_kept_and_named_like_the_models(migration_app):
    """Old databases enforce unique emails under another constraint name (or none)."""
    old = sa.MetaData()  # no naming rules: exactly how the old code created the table
    sa.Table("restaurants", old, sa.Column("id", sa.Integer, primary_key=True), sa.Column("name", sa.String, nullable=False))
    sa.Table("owners", old, sa.Column("id", sa.Integer, primary_key=True),
             sa.Column("email", sa.String, nullable=False), sa.Column("password_hash", sa.String, nullable=False),
             sa.Column("restaurant_id", sa.Integer, sa.ForeignKey("restaurants.id"), nullable=False),
             sa.Column("created_at", sa.DateTime), sa.UniqueConstraint("email"))
    old.create_all(db.engine)
    with db.engine.begin() as conn:
        conn.execute(sa.text("INSERT INTO restaurants (id, name) VALUES (1, 'Old')"))
        conn.execute(sa.text("INSERT INTO owners (id, email, password_hash, restaurant_id) VALUES (1, 'a@b.ma', 'x', 1)"))

    upgrade(directory=str(MIGRATIONS))

    assert drift() == []  # same name as the models now: no phantom difference
    owner = db.session.execute(sa.text("SELECT email FROM owners")).scalar()
    assert owner == "a@b.ma"  # data untouched
    with pytest.raises(sa.exc.IntegrityError):  # still unique
        with db.engine.begin() as conn:
            conn.execute(sa.text("INSERT INTO owners (id, email, password_hash, restaurant_id) VALUES (2, 'a@b.ma', 'y', 1)"))

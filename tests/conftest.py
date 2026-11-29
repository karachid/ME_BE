import os
import sys

# Must be set before `app` is imported (it builds a module-level app).
# SQLite in memory by default; set TEST_DATABASE_URL to run the whole suite on PostgreSQL
# (CI does; locally any empty PostgreSQL database works).
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or "sqlite://"
os.environ["SECRET_KEY"] = "test-secret"
# Tests assume the safe defaults, whatever a developer has in their own .env file.
# (Set to empty, not removed: an existing variable is never overridden by .env, and
# config treats an empty value as "not set".)
for _name in (
    "APP_ENV",
    "ALLOW_FILLDB",
    "IMAGE_FETCH_ALLOW_PRIVATE",
    "UPLOAD_DIR",
    "MEDIA_BASE_URL",
    "MAX_UPLOAD_MB",
    "VIEW_FLUSH_SECONDS",
):
    os.environ[_name] = ""
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest  # noqa: E402

from app import create_app  # noqa: E402
from utils import view_buffer  # noqa: E402
from models import Category, Item, Owner, Restaurant, Subcategory  # noqa: E402
from models.db import db  # noqa: E402


def _make_restaurant(name, email):
    resto = Restaurant(name=name)
    db.session.add(resto)
    db.session.flush()
    cat = Category(name="Boissons", restaurant_id=resto.id)
    db.session.add(cat)
    db.session.flush()
    sub = Subcategory(name="Cafés", category_id=cat.id)
    db.session.add(sub)
    db.session.flush()
    item = Item(name="Espresso", price=20, subcategory_id=sub.id)
    db.session.add(item)
    owner = Owner(email=email, restaurant_id=resto.id)
    owner.set_password("password123")
    db.session.add(owner)
    db.session.commit()
    return {"restaurant": resto.id, "sub": sub.id, "item": item.id}


@pytest.fixture()
def app(tmp_path):
    view_buffer.reset()
    app = create_app(
        {
            "VIEW_FLUSH_SECONDS": 0,  # 0 = write visits immediately
            "UPLOAD_DIR": str(tmp_path / "uploads"),  # throw-away photo folder
        }
    )
    with app.app_context():
        db.drop_all()
        db.create_all()
        app.ids = {
            "a": _make_restaurant("Resto A", "a@test.ma"),
            "b": _make_restaurant("Resto B", "b@test.ma"),
        }
        yield app
        db.session.remove()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def auth(client):
    """Headers for owner A."""
    res = client.post(
        "/auth/login", json={"email": "a@test.ma", "password": "password123"}
    )
    return {"Authorization": f"Bearer {res.get_json()['token']}"}

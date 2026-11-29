import os
import time

from flask import Flask, request
from flask_cors import CORS
from flask_migrate import Migrate, upgrade
from models.db import db
from routes.auth_routes import auth_routes
from routes.menu_routes import menu_routes
from routes.item_routes import item_routes
from routes.health_routes import health_routes
from routes.filldb_routes import filldb_routes
from routes.admin_items import admin_items
from routes.admin_categories import admin_categories
from routes.admin_dashboard import admin_dashboard
from routes.media_routes import media_routes
from models import Restaurant, Category, Subcategory, Item, Owner
from utils.cli import create_owner, rehost_images
from utils.storage import LocalStorage
from utils.logger import setup_logger
import config


def create_app(overrides=None):
    logger = setup_logger()
    app = Flask(__name__)
    logger.info("MenuXpert backend starting ...")

    @app.before_request
    def log_request_start():
        request.start_time = time.time()
        logger.info(f"➡️ {request.method} {request.path} from {request.remote_addr}")

    @app.after_request
    def log_request_end(response):
        duration = time.time() - request.start_time
        logger.info(
            f"⬅️ {request.method} {request.path} → {response.status_code} ({duration:.2f}s)"
        )
        return response

    CORS(app)

    app.config["SQLALCHEMY_DATABASE_URI"] = config.DB_URL
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["ALLOW_FILLDB"] = config.ALLOW_FILLDB
    app.config["SECRET_KEY"] = config.SECRET_KEY
    app.config["APP_ENV"] = config.APP_ENV
    app.config["VIEW_FLUSH_SECONDS"] = config.VIEW_FLUSH_SECONDS
    app.config["MEDIA_BASE_URL"] = config.MEDIA_BASE_URL
    app.config["IMAGE_FETCH_ALLOW_PRIVATE"] = config.IMAGE_FETCH_ALLOW_PRIVATE
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_MB * 1024 * 1024
    app.config["UPLOAD_DIR"] = config.UPLOAD_DIR or os.path.join(app.instance_path, "uploads")
    app.config.update(overrides or {})

    if not app.config["SECRET_KEY"]:
        # A guessable key would let anyone forge owner logins, so only allow the
        # development fallback on a local SQLite file, and never in production mode.
        if (
            app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite")
            and app.config["APP_ENV"] != "production"
        ):
            logger.warning("SECRET_KEY not set: using an insecure development key")
            app.config["SECRET_KEY"] = config.DEV_SECRET_KEY
        else:
            raise RuntimeError("SECRET_KEY environment variable is required")

    db.init_app(app)
    # Schema changes go through Alembic migrations (`flask db upgrade`), never implicitly
    # at start-up: that is how a production database stays in step with the code.
    Migrate(
        app,
        db,
        directory=os.path.join(os.path.dirname(os.path.abspath(__file__)), "migrations"),
        compare_type=True,
        render_as_batch=True,  # SQLite cannot ALTER most things in place
    )
    app.cli.add_command(create_owner)
    app.cli.add_command(rehost_images)
    app.extensions["storage"] = LocalStorage(app.config["UPLOAD_DIR"])

    app.register_blueprint(health_routes, url_prefix="/")
    app.register_blueprint(filldb_routes, url_prefix="/db")
    app.register_blueprint(auth_routes, url_prefix="/auth")
    app.register_blueprint(menu_routes, url_prefix="/api")
    app.register_blueprint(item_routes, url_prefix="/api")
    app.register_blueprint(admin_items, url_prefix="/admin/items")
    app.register_blueprint(admin_categories, url_prefix="/admin/categories")
    app.register_blueprint(admin_dashboard, url_prefix="/admin")
    app.register_blueprint(media_routes, url_prefix="/media")

    return app


app = create_app()

if __name__ == "__main__":
    # Development convenience: bring the local database up to date, then serve.
    # Production runs `flask db upgrade` as its own step instead (see the Dockerfile).
    with app.app_context():
        upgrade()
    app.run(host="0.0.0.0", port=5000, debug=False)

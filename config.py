import os

from dotenv import load_dotenv

# Local development convenience: read a `.env` file next to the project if there is one.
# Real environment variables always win, and production normally has no .env at all.
load_dotenv()


def _env(name, default=None):
    """Environment variable, treating an empty value (`NAME=`) like an unset one."""
    value = os.getenv(name)
    return default if value is None or value.strip() == "" else value.strip()


# "production" (set in the Docker image) never allows the insecure development key.
APP_ENV = _env("APP_ENV", "development").lower()

DB_URL = _env("DATABASE_URL", "sqlite:///menu.db")  # fallback for local testing

# Heroku-style URLs use "postgres://", which SQLAlchemy 2 no longer accepts.
if DB_URL.startswith("postgres://"):
    DB_URL = DB_URL.replace("postgres://", "postgresql://", 1)

# Signs login tokens. MUST be set to a long random value in production.
SECRET_KEY = _env("SECRET_KEY")
DEV_SECRET_KEY = "dev-only-secret-change-me"

# Menu visits are written to the database in batches (seconds between flushes).
VIEW_FLUSH_SECONDS = int(_env("VIEW_FLUSH_SECONDS", "10"))

# Uploaded photos. UPLOAD_DIR defaults to <instance folder>/uploads.
UPLOAD_DIR = _env("UPLOAD_DIR")
# Public base of stored files: "/media" (served by this app) or a CDN such as
# "https://cdn.example.com". Stored keys never contain it, so it can change freely.
MEDIA_BASE_URL = _env("MEDIA_BASE_URL", "/media")
MAX_UPLOAD_MB = int(_env("MAX_UPLOAD_MB", "10"))
# Development only: let "import from link" reach private addresses (never in production).
IMAGE_FETCH_ALLOW_PRIVATE = _env("IMAGE_FETCH_ALLOW_PRIVATE") == "1"

# /db/filldb wipes the database. Only enabled when explicitly requested.
ALLOW_FILLDB = _env("ALLOW_FILLDB") == "1"

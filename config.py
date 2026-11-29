import os

DB_URL = os.getenv("DATABASE_URL", "sqlite:///menu.db")  # fallback for local testing

# Heroku-style URLs use "postgres://", which SQLAlchemy 2 no longer accepts.
if DB_URL.startswith("postgres://"):
    DB_URL = DB_URL.replace("postgres://", "postgresql://", 1)

# Signs login tokens. MUST be set to a long random value in production.
SECRET_KEY = os.getenv("SECRET_KEY")
DEV_SECRET_KEY = "dev-only-secret-change-me"

# Menu visits are written to the database in batches (seconds between flushes).
VIEW_FLUSH_SECONDS = int(os.getenv("VIEW_FLUSH_SECONDS", "10"))

# Uploaded photos. UPLOAD_DIR defaults to <instance folder>/uploads.
UPLOAD_DIR = os.getenv("UPLOAD_DIR")
# Public base of stored files: "/media" (served by this app) or a CDN such as
# "https://cdn.example.com". Stored keys never contain it, so it can change freely.
MEDIA_BASE_URL = os.getenv("MEDIA_BASE_URL", "/media")
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "10"))
# Development only: let "import from link" reach private addresses (never in production).
IMAGE_FETCH_ALLOW_PRIVATE = os.getenv("IMAGE_FETCH_ALLOW_PRIVATE") == "1"

# /db/filldb wipes the database. Only enabled when explicitly requested.
ALLOW_FILLDB = os.getenv("ALLOW_FILLDB") == "1"

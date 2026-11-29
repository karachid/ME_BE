# MenuXpert

Digital menu for restaurants and cafés. Owners log in to a dashboard to mark items
sold out, change prices and run discounts. Customers scan a QR code and always see
the live menu.

- `app.py`, `routes/`, `models/` — Flask API
- `frontend/` — React + TypeScript + Tailwind (owner dashboard + public menu), Arabic (RTL) / French

## Run locally

```bash
# Backend
python -m venv mxp
source mxp/bin/activate          # Windows: mxp\Scripts\activate
pip install -r requirements-dev.txt   # app + test tools (requirements.txt = app only)
cp .env.example .env             # optional: local settings (never committed)
python app.py                    # http://localhost:5000 (creates/updates the SQLite database first)

# Create an owner login (new restaurant, or attach to an existing one)
flask --app app create-owner owner@example.com a-long-password --restaurant-name "My Café"
# or: ... --restaurant-id 1

# Frontend (second terminal)
cd frontend
npm install
npm run dev                      # http://localhost:5173 (proxies API calls to :5000)
# if a port is taken: BACKEND_URL=http://127.0.0.1:5055 PORT=5174 npm run dev
```

Customer menu: `http://localhost:5173/m/<restaurant_id>` (the QR page in the dashboard prints it).

## Configuration (environment variables)

Copy `.env.example` to `.env` for local development; in production set real environment
variables on the host. An empty value (`NAME=`) counts as "not set".

| Variable | Purpose |
|---|---|
| `APP_ENV` | `development` (default) or `production`. Production never allows the insecure development key. The Docker image sets it. |
| `SECRET_KEY` | **Required in production.** Signs login tokens. Use a long random value. |
| `DATABASE_URL` | Database URL. Defaults to local SQLite; use PostgreSQL in production. |
| `VIEW_FLUSH_SECONDS` | Menu visits are buffered and written in one batch at most this many seconds later (default 10). `0` writes immediately. |
| `UPLOAD_DIR` | Where uploaded photos are stored (default `instance/uploads`). **Must be persistent storage** in production. |
| `MEDIA_BASE_URL` | Public base of photo URLs: `/media` (served by this app) or a CDN such as `https://cdn.example.com`. |
| `MAX_UPLOAD_MB` | Largest accepted upload (default 10). |
| `ALLOW_FILLDB=1` | Enables `POST /db/filldb`, which **wipes the database** and loads sample data. Dev only. |
| `IMAGE_FETCH_ALLOW_PRIVATE=1` | Development only: lets "import from link" reach private/local addresses. Never in production. |
| `VITE_API_URL` | Frontend build only: backend URL when it is not served from the same origin. |

## Database and migrations

SQLite for development, PostgreSQL in production (`DATABASE_URL=postgresql://user:pass@host/db`).
The schema is managed by **Alembic migrations** (`migrations/versions/`). The app never
creates or alters tables by itself.

```bash
flask --app app db upgrade        # create / update the tables (safe to repeat)
flask --app app db migrate -m "describe the change"   # after changing a model
```

- `python app.py` runs the upgrade for you in development. With `flask run`, gunicorn or a
  script, run `flask --app app db upgrade` yourself first. The Docker image and the Procfile
  `release` step do it on every start/deploy.
- After `db migrate`, **read the generated file** before committing: autogenerate does not
  detect renames or data moves. A test fails when the models and the migrations disagree.
- Several servers starting at once on PostgreSQL are safe (a database lock serialises the
  upgrade). Set `RUN_MIGRATIONS=0` in the container to skip it.
- A database created before migrations existed is adopted by the first upgrade: nothing is
  deleted or rewritten, missing columns are added.
- Run the tests on PostgreSQL: `TEST_DATABASE_URL=postgresql://user:pass@localhost/emptydb pytest tests`
  (CI does this on every pull request).

## Docker

The image runs the API only (the frontend is built and hosted as static files).

```bash
docker build -t menuxpert-api .
docker run -p 8000:8000 -e SECRET_KEY=<long-random-value> -v menuxpert-data:/data menuxpert-api
# create the first owner inside the running container:
docker exec -it <container> flask --app app create-owner owner@example.com a-long-password --restaurant-name "My Café"
```

- Runs as a non-root user with gunicorn (2 workers x 4 threads) on `$PORT` (default 8000).
- Refuses to start without `SECRET_KEY` (`APP_ENV=production`).
- `/data` holds the photos and, if no `DATABASE_URL` is given, a SQLite file. Mount a volume
  there, or point `DATABASE_URL` at PostgreSQL and use object storage for photos.
- Built-in health check on `/`. On start the entrypoint runs `flask db upgrade`, then gunicorn.

## Continuous integration

`.github/workflows/ci.yml` runs on every pull request and push to `develop` / `main`:
backend tests (SQLite, and the whole suite again on PostgreSQL 16), frontend type-check + build + `npm audit`, and a Docker build that checks the
image refuses to start without a secret, answers requests and does not run as root.
Dependabot (`.github/dependabot.yml`) opens weekly pull requests for outdated dependencies.

## Performance notes

- The public menu (`GET /api/restaurants/<id>/menu/full`) loads the whole tree in 4 queries and
  is sent with `Cache-Control: public, max-age=30, stale-while-revalidate=60` and an `ETag`
  (revalidation returns `304`). Put a CDN in front of it: customers then rarely reach the
  server. An owner's change reaches customers within about 30 seconds; the owner's own
  preview (`?preview=1`) is never cached.
- Visit counts are buffered in memory per worker and flushed in batches, so a scan never
  waits on a database write. If a worker is killed hard (SIGKILL), its last few seconds of
  visits are lost; a normal shutdown flushes them.
- The customer page loads only its own code and a self-hosted font (no third-party requests).

## Tests

```bash
pip install pytest
pytest tests
cd frontend && npm run build     # type-check + production build
```

## Product photos

Photos are **hosted by the app**, never hotlinked, so a photo cannot disappear when some
other website changes. Owners can upload from the phone gallery/camera, or paste a link:
the server downloads the picture once and keeps its own copy.

- Uploads are verified by actually decoding them, size/pixel capped, rotated upright,
  stripped of all metadata (GPS, camera) and stored as WebP at 400 px and 800 px.
- Link import refuses internal addresses (SSRF protection), re-checks every redirect and
  limits size and time.
- Files get random names and are never overwritten, so they are cached for a year.
- To move photos that still point to external websites onto our storage:
  `flask --app app rehost-images --dry-run`, then `flask --app app rehost-images`
  (safe to repeat; links that fail are left untouched and reported).
- Storage today is a folder on disk (`utils/storage.py`). On hosts with an ephemeral disk
  (most free tiers) uploads would be lost on every deploy: use a persistent volume, or add
  an S3-compatible backend behind the same small interface before deploying there.

## API

- `POST /auth/login`, `GET /auth/me`, `POST /auth/change-password`
- Owner (Bearer token, always scoped to the owner's own restaurant):
  - `/admin/items/*` (add, update, delete, `bulk` for many items at once, `POST|DELETE /<id>/image` for the photo)
  - `/admin/categories/*` (a category that still holds items cannot be deleted)
  - `GET /admin/stats?days=7|14|30|90` (KPIs, visits per day, menu-quality checks)
  - `GET /admin/activity` (who changed what), `PATCH /admin/restaurant`
- Public: `GET /media/<key>.webp` (photos), `GET /api/restaurants/<id>/menu/full`, `POST /api/restaurants/<id>/view` (counts a visit, once per visitor per 30 min)

## Admin app screens

Overview (visits chart, menu health, activity), Menu (inline price/availability, bulk
actions), Categories, Promotions, QR & share, Settings. Arabic (RTL) and French.

To let phones on your Wi-Fi open the menu in development, open the admin from your PC's
network address (e.g. `http://192.168.1.20:5173`) rather than `localhost`, and allow port
5173 in the Windows firewall for private networks.

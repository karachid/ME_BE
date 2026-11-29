# CLAUDE.md - MenuXpert

Instructions for working on this repository. This file describes MenuXpert only.

## What this is

**MenuXpert** is a cloud SaaS for digital menus for cafés and restaurants (first market:
Morocco). Owners manage their menu from a phone or computer; customers scan a QR code and
always see the live menu. It is a multi-tenant web service, not an offline desktop app.

Principles:
- **Fast on a bad connection.** The customer menu is the product people see. Keep it small,
  cached and quick on cheap Android phones over mobile data.
- **Simple for non-technical owners.** Large touch targets, few clicks, clear wording.
- **Arabic (RTL) is a first-class language, French second.** Every user-visible string needs
  both. Check the layout in RTL.
- **Tenant isolation is non-negotiable.** One restaurant must never see or change another's data.

## Stack and layout

- Backend: Flask 3, Flask-SQLAlchemy, PyJWT, Pillow, gunicorn. SQLite for development,
  PostgreSQL in production, schema via Alembic migrations. Python 3.12.
- Frontend: React 18 + TypeScript + Tailwind 4 + Vite, in `frontend/`.
- `app.py` (factory `create_app`), `config.py` (all settings come from environment variables),
  `models/`, `routes/` (blueprints), `utils/` (auth, images, fetch, storage, view buffer, CLI),
  `tests/`, `docs/BACKLOG.md` (what to build next and in what order).

## Commands

```powershell
pip install -r requirements-dev.txt     # backend + test tools
pytest tests -q                         # backend tests (must stay green)
python app.py                           # API on :5000 (upgrades the SQLite db, dev secret key)
flask --app app db upgrade              # apply migrations (needed with flask run / gunicorn)
cd frontend; npm install
npm run dev                             # app on :5173, proxies the API
npm run build                           # type-check + production build (must stay green)
flask --app app create-owner EMAIL PASSWORD --restaurant-id 1
```

## Rules for changes

**Security (check every time)**
- Every `/admin/*` route uses `@require_owner` and filters by `g.owner.restaurant_id`.
  A new admin endpoint needs a test proving another restaurant's data is unreachable (404/403).
- Never trust uploads or links: photos are decoded and re-encoded (`utils/images.py`); links go
  through `utils/fetch.py` (SSRF protection). Do not add another way to fetch user-supplied URLs.
- Secrets only from the environment. Never commit `.env`. `APP_ENV=production` must refuse to
  start without `SECRET_KEY`. Dangerous switches (`ALLOW_FILLDB`, `IMAGE_FETCH_ALLOW_PRIVATE`)
  must stay off by default and are never set in production.
- User-facing error messages must be safe to show (no stack traces, no internals).

**Code**
- Keep routes thin and modules small. Validate input and return clear 400 errors, never 500.
- **Every model change needs an Alembic migration.** Run `flask --app app db migrate -m "..."`,
  then read and fix the generated file in `migrations/versions/` (autogenerate misses renames
  and data moves), then `flask --app app db upgrade`. Generate against a fresh database, not
  your dev one. `tests/test_migrations.py` fails if models and migrations disagree. Never edit a
  migration that has been merged: add a new one. The app never creates tables itself.
- Code must work on **SQLite and PostgreSQL**. Avoid SQLite-only or PostgreSQL-only SQL; run the
  suite on both when touching queries (`TEST_DATABASE_URL`, see README).
- Customer-facing pages must stay light: no new heavy dependencies on the public route, no
  third-party requests (fonts are self-hosted).
- Per-process state (rate limit, visit buffer) is known and documented; do not add more of it.

**Tests**
- Backend features ship with tests. Prefer testing behaviour over implementation.
- Tests must not depend on a developer's `.env` (see `tests/conftest.py`).
- After UI changes, check at phone width, in Arabic (RTL) and in French.

## Git

- Branches: `feature/<name>` from `develop`, pull request into `develop`; release by pull
  request from `develop` to `main`. Never push directly to `main` or `develop`.
- Small, focused commits with a clear message. **Do not add `Co-Authored-By` lines** or any
  tool attribution to commits or pull requests.
- `.gitattributes` enforces LF for Dockerfile, Procfile, `.env.example` and workflows.
- Do not commit generated or local files: `instance/` (database, uploaded photos), `.env`,
  `node_modules/`, `dist/`, logs.

## Where things are decided

- Product scope and order of work: `docs/BACKLOG.md`.
- Configuration reference: `.env.example` and the README table.

#!/bin/sh
# Container start: bring the database schema up to date, then serve.
set -e

# Safe on every start, and when several containers start together (PostgreSQL lock).
# Set RUN_MIGRATIONS=0 to skip, e.g. when a release step already ran them.
if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
    flask --app app db upgrade
fi

exec gunicorn app:app --bind "0.0.0.0:${PORT:-8000}" --workers 2 --threads 4 --timeout 30 --graceful-timeout 20 --access-logfile - --error-logfile -

#!/bin/sh
# Runs before every command in the container (serve, run, embed...).
# With a database, bring its schema up to date first: a no-op when it already is. Then run the command.
set -e
if [ -n "$DATABASE_URL" ]; then
  alembic upgrade head
fi
exec "$@"

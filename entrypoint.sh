#!/bin/sh
set -e

echo "→ Migrazioni DB..."
python manage.py migrate --no-input

# Nothing else deletes the expired rows of django_session
echo "→ Pulizia sessioni scadute..."
python manage.py clearsessions || echo "clearsessions failed, going on"

echo "→ collectstatic..."
python manage.py collectstatic --no-input

echo "→ Avvio Gunicorn..."
exec gunicorn config.wsgi:application -c gunicorn_config.py

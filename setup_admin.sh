#!/bin/bash
set -e

if [ ! -f .env ]; then
    echo "Errore: file .env non trovato."
    exit 1
fi

# Take the values as written in .env, minus the outer quotes: no shell or
# Compose expansion, so the password is exactly the one in the file
for name in DJANGO_SUPERUSER_USERNAME DJANGO_SUPERUSER_EMAIL ADMIN_EMAIL DJANGO_SUPERUSER_PASSWORD; do
    value=$(sed -n "s/[[:space:]]*\$//; s/^$name=[[:space:]]*//p" .env | tail -n 1)
    case $value in \"*\"|\'*\') value=${value:1:-1} ;; esac
    printf -v "$name" '%s' "$value"
done

USERNAME="${DJANGO_SUPERUSER_USERNAME:-admin}"
EMAIL="${DJANGO_SUPERUSER_EMAIL:-${ADMIN_EMAIL:-admin@example.com}}"
PASSWORD="${DJANGO_SUPERUSER_PASSWORD}"

if [ -z "$PASSWORD" ]; then
    echo "Errore: DJANGO_SUPERUSER_PASSWORD non impostata nel .env"
    exit 1
fi

echo "→ Creazione/reset superuser: $USERNAME ($EMAIL)"

# The values travel on stdin, never inside the Python source
printf '%s\n' "$USERNAME" "$EMAIL" "$PASSWORD" | docker compose exec -T web python manage.py shell -c "
import sys
from django.contrib.auth import get_user_model
username, email, password = sys.stdin.read().split('\n')[:3]
User = get_user_model()
user, created = User.objects.get_or_create(
    username=username,
    defaults={'email': email, 'is_staff': True, 'is_superuser': True}
)
if not created:
    user.email = email
    user.is_staff = True
    user.is_superuser = True
user.set_password(password)
user.save()
print('Creato' if created else 'Aggiornato', f'superuser: {user.username} ({user.email})')
"

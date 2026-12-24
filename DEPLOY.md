# Deploy — Animal Shelter WebApp

## VPS prerequisites

- Ubuntu 24.04 / Debian 13 (recommended)
- RAM: 1 GB minimum, 2 GB recommended
- **Docker CE** + **Docker Compose plugin** installed
- Ports **80** and **443** open in the firewall
- DNS **A** records for `yourdomain.com` and `www.yourdomain.com` → VPS IP
  (DNS propagation can take up to 24h — verify with `dig yourdomain.com` before proceeding)

### Installing Docker (Ubuntu/Debian)
```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER   # then log out and back in
docker compose version          # check: should show v2.x
```

---

## Initial setup

```bash
git clone <repo-url>
cd animal-shelter-webapp
cp .env.example .env
chmod +x deploy.sh setup_admin.sh
```

### Configure .env

Open `.env` and set **all** the real values:

| Variable | Production value |
|---|---|
| `DJANGO_ENVIRONMENT` | `production` |
| `SECRET_KEY` | random string (50+ chars) — `python3 -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `DEBUG` | `False` |
| `IS_LOCAL` | `False` |
| `ALLOWED_HOSTS` | `yourdomain.com,www.yourdomain.com` |
| `DB_HOST` | `db` |
| `DB_PASSWORD` | random string — `openssl rand -hex 32` |
| `REDIS_URL` | `redis://redis:6379/1` |
| `REDIS_PASSWORD` | random string — `openssl rand -hex 32` (required by the redis container) |
| `CSRF_TRUSTED_ORIGINS` | `https://yourdomain.com,https://www.yourdomain.com` |
| `CORS_ALLOWED_ORIGINS` | `https://yourdomain.com,https://www.yourdomain.com` |
| `SECURE_SSL_REDIRECT` | `True` |
| `CLOUDINARY_*` | Cloudinary account credentials |
| `RECAPTCHA_*` | keys from Google reCAPTCHA v2 |
| `EMAIL_*` | Brevo SMTP credentials |
| `DEFAULT_FROM_EMAIL` | sender verified in Brevo |
| `STAFF_EMAIL` | who receives the messages of the contact form |
| `ADMIN_EMAIL` | who receives the site errors and the Let's Encrypt notices |
| `DJANGO_SUPERUSER_PASSWORD` | secure admin password |

Avoid `$` in the other secrets, or put the value in single quotes: Docker Compose
expands it, so `DB_PASSWORD=pa$word` becomes `pa`. Do this before the first deploy:
PostgreSQL keeps the password it was created with. The `DJANGO_SUPERUSER_*`
values are taken exactly as written, so do not add a comment on the same line.

`first-deploy` stops if the passwords or the three addresses (`DEFAULT_FROM_EMAIL`,
`STAFF_EMAIL`, `ADMIN_EMAIL`) are still the examples of `.env.example`.

Also fill in your shelter's public data in `config/shelter_config.py`, and set the
address of your privacy policy in `templates/contacts/contact.html` (now `href="#"`).
Commit these changes in your fork, or a later `git pull` on the server may refuse them.

---

## First deploy

```bash
./deploy.sh first-deploy
```

The script runs, in order:

1. **Prerequisites** — checks Docker, `.env` and critical variables
2. **Domain** — reads the domain from `ALLOWED_HOSTS`, updates `nginx/conf.d/default.conf`
3. **Build** — builds the production image and starts db, redis, web
4. **SSL** — obtains the Let's Encrypt certificate via Certbot (webroot challenge)
5. **Cron** — optionally adds automatic renewal to the crontab
6. **Admin** — creates the Django superuser from the credentials in `.env`
7. **Smoke test** — verifies that homepage, dogs, contacts and static respond 200

**Estimated time:** 5–10 minutes (depends on build speed and DNS)

---

## Updates

```bash
./deploy.sh update
```

Runs: `git pull` (`main`) → pull the pinned db/redis/nginx images → rebuild the
web image (refreshing the Python base image) → restart the stack → smoke test.
DB migrations are applied automatically on container startup (`entrypoint.sh`).

If the server was last updated before 24 December 2026, run
`git pull --ff-only origin main` first: the old script reports "Web not responding"
even when the site works, and does not reload nginx.

---

### Changing the example values on an installed server

Edit everything except `DB_PASSWORD` in `.env`, then run this block as a whole.
PostgreSQL keeps the password it was created with, so it has to change there too;
if a step fails the following ones do not run:

```bash
NEW=$(openssl rand -hex 32) &&
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" "$POSTGRES_DB"' <<< "ALTER USER CURRENT_USER PASSWORD '$NEW';" &&
sed -i "s/^DB_PASSWORD=.*/DB_PASSWORD=$NEW/" .env &&
docker compose up -d &&
docker compose exec nginx nginx -s reload
```

If you changed `DJANGO_SUPERUSER_PASSWORD`, also run `./setup_admin.sh`.
A new `SECRET_KEY` only logs everybody out.

---

## Useful commands

```bash
# Live logs
docker compose logs -f web
docker compose logs -f nginx

# Django shell
docker compose exec web python manage.py shell

# Reset admin password
./setup_admin.sh

# Database backup
docker compose exec -T db sh -c 'pg_dump --clean --if-exists -U "$POSTGRES_USER" "$POSTGRES_DB"' > ~/backup_$(date +%Y%m%d).sql

# Database restore: replaces the current data, or changes nothing if it fails
docker compose stop web
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 --single-transaction -U "$POSTGRES_USER" "$POSTGRES_DB"' < ~/backup.sql
docker compose up -d web
docker compose exec nginx nginx -s reload

# Manual SSL renewal
docker compose --profile certbot run --rm certbot renew
docker compose exec nginx nginx -s reload

# Check Django configuration
docker compose exec web python manage.py check --deploy

# Recreate web only (after editing .env)
docker compose up -d web
docker compose exec nginx nginx -s reload   # web may have a new IP
```

---

## Troubleshooting

**nginx won't start / certificate error**
The certificate does not exist yet. Re-run `./deploy.sh first-deploy` — the script handles the HTTP→HTTPS bootstrap.

**502 Bad Gateway**
The web container is not ready or crashed.
```bash
docker compose logs --tail=50 web
docker compose up -d web   # restart
docker compose exec nginx nginx -s reload   # if web is fine: nginx may use its old IP
```

**413 Request Entity Too Large (photo upload in the admin)**
`first-deploy` sets the limit to 30 MB per form. It is still 6 MB on servers set up
earlier, or if `default.conf` already had your domain:
```bash
sed -i 's/client_max_body_size 6M;/client_max_body_size 30M;/' nginx/conf.d/default.conf
docker compose exec nginx nginx -s reload
```
If your fork has its own committed `default.conf`, change the value there instead.

**Database connection refused**
```bash
docker compose ps db       # check it is healthy
docker compose up -d db    # restart if needed
```

**collectstatic fails (PermissionError)**
Volume permissions issue. Fix:
```bash
docker compose down
docker volume rm animal-shelter-webapp_staticfiles
docker compose up -d
```

**reCAPTCHA doesn't work**
Make sure `RECAPTCHA_PUBLIC_KEY` and `RECAPTCHA_PRIVATE_KEY` in `.env` are the real domain keys (not the test keys).

**Certbot fails (Challenge failed)**
DNS is not pointing to the VPS yet. Check with:
```bash
dig +short yourdomain.com    # should return the VPS IP
curl -s ifconfig.me          # VPS IP
```
Wait for DNS propagation and try again.

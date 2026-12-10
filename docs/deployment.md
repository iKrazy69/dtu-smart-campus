# Deployment

> **Status: not executed yet.** Everything below is prepared and the production Compose file validates, but no server has been created: that needs your own cloud account. Follow the steps, then replace this note with the real URL and the date it went live.

## Plan

One small Linux VM running the same Docker Compose stack as on your Mac, plus Caddy for HTTPS.

```
Internet ──443──> Caddy (Let's Encrypt certificate)
                   └──> nginx (frontend container: React files, /api proxy)
                          └──> FastAPI (2 uvicorn workers) ──> PostgreSQL 17 (volume)
                                                          └──> Redis 7 <── Celery worker + beat
```

Why this option:
- **Azure for Students** gives students free credit without a credit card, and you are a student. Check the current amount and terms on the Azure for Students page.
- **One VM + Compose** is the same setup you already run locally, so there is little new to learn and nothing extra to pay for (no managed database or container service).
- **Caddy** gets and renews HTTPS certificates by itself.
- **Free hostname:** Azure can give the VM a DNS name like `smartcampus-moksh.centralindia.cloudapp.azure.com`, which works with Let's Encrypt, so you do not need to buy a domain.

The other option in the brief, **Azure Container Apps + Azure Database for PostgreSQL Flexible Server**, is more "managed", but costs more and needs one extra step: allow the `btree_gist` extension in the server parameter `azure.extensions` before running the migrations.

## What it is and is not

Online is not the same as production-ready. This deployment has HTTPS, secrets outside git, health checks, automatic restarts, daily database backups, logs and optional error monitoring. It does **not** have high availability (one VM), automatic scaling, off-site backups, a staging environment or a load-tested capacity plan for real university traffic. That is fine for a portfolio demo; say so in interviews.

## 1. Create the VM (Azure portal)

1. Activate Azure for Students and sign in to portal.azure.com.
2. Create a resource → Virtual machine:
   - Image: **Ubuntu Server 24.04 LTS**
   - Size: **B2s** (2 vCPU, 4 GiB RAM). Building the images needs the memory; 1 GiB sizes are too small.
   - Region: **Central India** (closest to Delhi).
   - Authentication: **SSH public key**, username `azureuser`. Download the key (`.pem`).
   - Inbound ports: **SSH (22), HTTP (80), HTTPS (443)**.
3. After it is created: VM → Overview → **DNS name** → Configure → set a label, e.g. `smartcampus-moksh`. Note the full name, e.g. `smartcampus-moksh.centralindia.cloudapp.azure.com`. This is your `DOMAIN`.
4. Optional but recommended: VM → Networking → restrict SSH (22) to your own IP address.

## 2. Connect and install Docker

On your Mac (use the path of the downloaded key):

```
chmod 600 ~/Downloads/smartcampus-key.pem
```

```
ssh -i ~/Downloads/smartcampus-key.pem azureuser@smartcampus-moksh.centralindia.cloudapp.azure.com
```

On the server:

```
curl -fsSL https://get.docker.com -o get-docker.sh
```

```
sudo sh get-docker.sh
```

```
sudo usermod -aG docker azureuser
```

Log out (`exit`) and SSH in again so the group change applies. Check:

```
docker compose version
```

## 3. Get the code and set the secrets

The repository must be on GitHub first (you create it and push). If it is public:

```
git clone https://github.com/iKrazy69/dtu-smart-campus.git
```

```
cd dtu-smart-campus
```

```
cp .env.example .env
```

Generate two secrets (run twice, copy each output):

```
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Edit `.env` with `nano .env` and set:

```
ENVIRONMENT=production
DOMAIN=smartcampus-moksh.centralindia.cloudapp.azure.com
POSTGRES_PASSWORD=<first secret>
JWT_SECRET=<second secret>
COOKIE_SECURE=true
EMAIL_BACKEND=console
```

Protect it:

```
chmod 600 .env
```

`.env` never leaves the server and is ignored by git.

## 4. Start it

```
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

The first build takes several minutes. Then:

```
docker compose -f docker-compose.yml -f docker-compose.prod.yml ps
```

All services should be `running` (and `healthy` where there is a health check); `migrate` shows `exited (0)`.

Check from anywhere:

```
curl https://smartcampus-moksh.centralindia.cloudapp.azure.com/api/v1/health/ready
```

Expected: `{"status":"ok","checks":{"database":"ok","redis":"ok"}}`

## 5. Create the first university and admin

Either a real setup:

```
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm backend python -m app.cli create-tenant --name "DTU (demo data)" --slug dtu
```

```
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm backend python -m app.cli create-user --tenant dtu --email you@example.com --name "Moksh Kumar" --role admin
```

(it asks for the password), or the demo data for a portfolio site:

```
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm backend python -m app.seed --allow-production
```

In production the seed gives admin and manager accounts **random passwords, printed once** (save them); student accounts keep `DemoStudent#2026` so visitors can try the app. Keep the "(demo data)" names so nobody mistakes it for a real university system.

## 6. Daily backups

```
crontab -e
```

Add this line, save and exit:

```
30 3 * * * /home/azureuser/dtu-smart-campus/deploy/backup.sh >> /home/azureuser/backup.log 2>&1
```

It writes `backups/smartcampus-YYYY-MM-DD.sql.gz` every night at 03:30 and keeps 14. These stay on the same VM; for real use, also copy them elsewhere (for example Azure Blob Storage).

Restore a backup into a fresh database:

```
gunzip -c backups/smartcampus-2027-01-15.sql.gz | docker compose -f docker-compose.yml -f docker-compose.prod.yml exec -T postgres psql -U smartcampus smartcampus
```

## 7. Logs, monitoring, updates

| Task | Command or setting |
|---|---|
| Follow API logs | `docker compose -f docker-compose.yml -f docker-compose.prod.yml logs -f backend` |
| Worker logs (emails, jobs) | `... logs -f worker` |
| Is it healthy? | `https://<DOMAIN>/api/v1/health/ready` (point a free uptime checker at it) |
| Error monitoring | Create a free Sentry project, put `SENTRY_DSN=...` in `.env`, restart |
| Deploy a new version | `git pull` then the same `up -d --build` command; the `migrate` job applies new migrations first |
| Stop paying while unused | Azure portal → VM → Stop (deallocate). The disk and data stay |

## 8. Real email (optional)

Set in `.env`: `EMAIL_BACKEND=smtp`, `SMTP_HOST`, `SMTP_PORT=587`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM`, then restart. Many email providers have a free tier; use an app password, never your personal account password.

## 9. Checklist before calling it live

- [ ] `https://<DOMAIN>` shows the app with a valid certificate
- [ ] `/api/v1/health/ready` returns ok
- [ ] Sign in, book, cancel, see the notification
- [ ] `ENVIRONMENT=production` (startup refuses a weak `JWT_SECRET`)
- [ ] Backup cron installed and one backup file exists
- [ ] SSH restricted to your IP
- [ ] README updated with the live URL and the date

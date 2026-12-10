# Phase 10 – Public deployment

> **Status: prepared, not executed.** It needs your Azure account; the exact steps are in [`docs/deployment.md`](../deployment.md).

## 1. What was prepared

| File | Job |
|---|---|
| `docker-compose.prod.yml` | Production overrides: `ENVIRONMENT=production`, secure cookies, required secrets, Caddy on 80/443, the frontend port no longer published |
| `deploy/Caddyfile` | HTTPS with automatic Let's Encrypt certificates, HSTS, compression, forwarding to nginx |
| `deploy/backup.sh` | Nightly `pg_dump`, compressed, last 14 kept |
| `backend/app/cli.py` | `create-tenant` and `create-user` commands for a real setup (the password is asked for, never typed on the command line) |
| `app/seed.py --allow-production` | Demo data on a public site, with random passwords for admin and manager accounts |
| `docs/deployment.md` | Step-by-step guide for an Azure for Students VM |

## 2. Key concepts

- **Reverse proxy:** a server in front of your app that receives every request. Caddy terminates HTTPS; nginx serves static files and forwards `/api`.
- **TLS certificates via ACME:** Caddy proves to Let's Encrypt that it controls the domain (it answers a challenge on port 80) and gets a free certificate, renewed automatically.
- **Secrets management:** secrets live only in `.env` on the server (permissions 600), never in git or images. The app refuses to start in production with the development secret.
- **Immutable images, repeatable deploys:** the server builds the same Dockerfiles as CI. Updating is `git pull` plus `up -d --build`; migrations run first automatically.
- **Backups and restore:** a backup you have never restored is a hope, not a backup. The guide includes the restore command.

## 3. Interview questions

**1. How is your app deployed?**
On one Linux VM with Docker Compose: Caddy for HTTPS, nginx serving the React build and proxying the API, FastAPI with two uvicorn workers, a Celery worker with beat, PostgreSQL and Redis. Only ports 80 and 443 are open. Secrets come from an `.env` file on the server.

**2. How do you handle HTTPS?**
Caddy obtains and renews a Let's Encrypt certificate automatically for the VM's DNS name and adds HSTS. Cookies are `Secure` in production, and the app refuses to start if that setting is off.

**3. What happens when you deploy a new version with a database change?**
`docker compose up -d --build` rebuilds the images, then the one-off `migrate` service runs `alembic upgrade head` before the backend and worker start. If the migration fails, the new version does not start.

**4. Is it production-ready?**
It has HTTPS, secrets outside git, health checks, restarts, backups, logs and optional error monitoring. It is not highly available (one VM), does not scale automatically, keeps backups on the same machine and has no staging environment. For a real university I would move to a managed PostgreSQL with point-in-time recovery, at least two app instances behind a load balancer, off-site backups and a staging environment.

**5. How would you scale it?**
The API is stateless (tokens and Redis), so add more API containers behind the proxy. Run Celery workers separately from a single beat process. Move PostgreSQL to a managed service with a read replica for analytics. The exclusion constraint keeps bookings correct however many API instances run, because the guarantee is in the database.

## 4. How to explain this phase in an interview

"I deploy the same Compose stack I run locally onto a small VM, with Caddy adding automatic HTTPS and only ports 80 and 443 open. Secrets are in a server-side env file, migrations run automatically before the app starts, and a nightly job backs up the database. I am clear that it is a single-VM demo, and I can explain what I would change for real production."

# Phase 9 – Docker, Docker Compose and GitHub Actions

Goal: the whole platform starts with one command on any machine with Docker, and every push is checked automatically.

> **Status:** the Dockerfiles, Compose file and CI workflow are written, the Compose file validates (`docker compose config`), and every command the containers run was tested outside Docker with a production-only install. The images themselves were **not built** in the development workspace, because it cannot reach Docker Hub. The first real build happens on your Mac (steps below) or in GitHub Actions after the first push.

## 1. Install Docker on the Mac (colima)

colima is a free Docker engine for macOS that runs in the background (no Docker Desktop licence needed).

```
brew install colima docker docker-compose
```

Let the `docker` command find the Compose plugin (one time):

```
mkdir -p ~/.docker/cli-plugins
```

```
ln -sfn /opt/homebrew/opt/docker-compose/bin/docker-compose ~/.docker/cli-plugins/docker-compose
```

Start the engine (2 CPUs and 4 GB RAM is plenty):

```
colima start --cpu 2 --memory 4
```

Check:

```
docker compose version
```

## 2. Run everything

From the project folder:

```
cp .env.example .env
```

Edit `.env` and set `POSTGRES_PASSWORD` and `JWT_SECRET` (generate one with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`). Then:

```
docker compose up --build
```

Open http://localhost:8080. In a second terminal, add the demo data once:

```
docker compose run --rm backend python -m app.seed
```

Stop with Ctrl+C. `docker compose down` removes the containers; add `-v` to also delete the database volume.

Note: the brew-service PostgreSQL and Redis on your Mac use ports 5432 and 6379, but the Compose services do not publish those ports, so both can run side by side. Only port 8080 is published.

## 3. What each file does

| File | Job |
|---|---|
| `backend/Dockerfile` | `python:3.12-slim`, uv (pinned) installs exactly `uv.lock` without dev tools, runs as a non-root user, health check on `/api/v1/health`, uvicorn with 2 workers, `--proxy-headers` so rate limits see the real client IP, and no `Server` header |
| `backend/.dockerignore` | Keeps `.venv`, `.env`, tests and caches out of the image |
| `frontend/Dockerfile` | Two stages: Node 22 builds the React app; the final image is only nginx plus the built files (no Node, no source, no `node_modules`) |
| `frontend/nginx/default.conf` | Serves the app, falls back to `index.html` for client-side routes, forwards `/api` and `/docs` to the backend, caches hashed assets for a year, and takes the real client IP from trusted proxies only |
| `frontend/nginx/security-headers.conf` | CSP (`script-src 'self'`, no inline scripts), `nosniff`, `X-Frame-Options: DENY`, Referrer-Policy, Permissions-Policy |
| `docker-compose.yml` | postgres:17, redis:7, a one-off `migrate` job (`alembic upgrade head`), backend, worker (Celery with beat), frontend on port 8080, with health checks and start order |
| `.env.example` | The settings Compose reads from `.env` |
| `.github/workflows/ci.yml` | On every push and pull request: backend lint + migration check + tests against real PostgreSQL and Redis service containers; frontend lint + tests + build; then both Docker images are built |

## 4. Start order (why `depends_on` matters)

```
postgres (healthy) ──> migrate (alembic upgrade head, exits 0)
                                   ├──> backend (healthy) ──> frontend
redis (healthy) ───────────────────┴──> worker
```

The backend never starts on an old schema, and nginx never forwards to a backend that is not answering yet.

## 5. Bugs this phase found

Running the image's exact install (`uv sync --frozen --no-dev`) and start commands outside Docker found two problems that the normal dev setup hid:
- **The Celery worker could not start:** Kombu's Redis transport imports `packaging`, which had only been installed because the test tools depend on it. Fixed by depending on `celery[redis]`.
- **The API could not start with Sentry enabled:** Sentry SDK 3 removed the `send_default_pii` option. Replaced with its `data_collection` setting, and a test now starts the app with a Sentry DSN.

## 6. CI in one picture

```
push / pull request
 ├─ backend:  uv sync → ruff → alembic upgrade + check → pytest (Postgres + Redis services)
 ├─ frontend: npm ci → oxlint → vitest → vite build
 └─ docker (after both pass): compose config → build backend image → build frontend image
```

A red cross on GitHub shows which step failed; click it to read the log.

## 7. Interview questions

**1. Why one backend image for the API, the worker and the migrations?**
They are the same code with different commands. One image means one build, one set of dependencies and no chance of the worker running different code from the API. Compose passes a different `command` for each.

**2. How do you make sure migrations run before the app starts?**
A one-off `migrate` service runs `alembic upgrade head` after PostgreSQL is healthy; the backend and worker wait for it with `condition: service_completed_successfully`. If a migration fails, the app does not start on a half-migrated schema.

**3. Why a multi-stage build for the frontend?**
The build needs Node and hundreds of packages; serving needs only static files. The first stage builds, the second copies only `dist/` into nginx. The final image is small and has no build tools to exploit.

**4. How does the real client IP reach the rate limiter through two proxies?**
nginx trusts `X-Forwarded-For` only from private Docker networks (`set_real_ip_from`), so its `$remote_addr` is the real client when the request came through Caddy, and it sends that single address on to uvicorn, which runs with `--proxy-headers`. The backend port is never published, so nobody can talk to it directly and fake the header.

**5. What does CI protect you from?**
Merging code that fails lint, tests, a migration/model mismatch, a broken production build or a Dockerfile that no longer builds. The tests run against real PostgreSQL and Redis, so the exclusion constraint and concurrency tests run in CI too.

## 8. How to explain this phase in an interview

"Everything runs with `docker compose up`: PostgreSQL, Redis, a migration job, the API, the Celery worker and nginx serving the React build. Images are small, non-root, health-checked and started in the right order. GitHub Actions lints and tests both halves against real PostgreSQL and Redis and builds the images on every push. Running the image's exact install outside Docker caught two startup bugs before anyone deployed."

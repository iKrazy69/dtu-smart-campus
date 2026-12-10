# Phase 1 – Backend foundations

Goal: a FastAPI app that starts, reads its settings from the environment, talks to PostgreSQL and Redis, returns errors in one clean format, and tells a load balancer whether it is healthy.

## 1. Start the services on your Mac (one time)

Shortcut: `bash scripts/setup-mac.sh` (from the project folder) runs every command in sections 1 and 2, skips what already exists, runs the tests, and saves the output to `setup-mac.log`. The steps are listed below so you know what it does.

Install PostgreSQL 17 and Redis (Node 22 comes later, in Phase 6):

```
brew install postgresql@17
```

```
brew install redis
```

PostgreSQL 17 and Node 22 from Homebrew are "keg-only": Homebrew installs them but does not put them on your PATH. These two lines add them to your shell for good.

```
echo 'export PATH="/opt/homebrew/opt/postgresql@17/bin:$PATH"' >> ~/.zshrc
```

```
echo 'export PATH="/opt/homebrew/opt/node@22/bin:$PATH"' >> ~/.zshrc
```

```
source ~/.zshrc
```

Start PostgreSQL and Redis as background services (they also start again after a reboot):

```
brew services start postgresql@17
```

```
brew services start redis
```

Check both say `started`:

```
brew services list
```

Create a database user and two databases. The user `smartcampus` owns both, which lets it install the `btree_gist` extension we need in Phase 2.

```
psql postgres -c "CREATE ROLE smartcampus WITH LOGIN PASSWORD 'smartcampus' CREATEDB;"
```

```
createdb -O smartcampus smartcampus
```

```
createdb -O smartcampus smartcampus_test
```

The password `smartcampus` is only for your laptop. Production gets a real secret.

## 2. Run the backend

All commands from the backend folder:

```
cd "/Users/moksh/VS CODE/dtu-smart-campus/backend"
```

```
cp .env.example .env
```

```
uv sync
```

```
uv run alembic upgrade head
```

```
uv run python -m app.seed
```

```
uv run uvicorn app.main:app --reload
```

Open http://localhost:8000/docs to see every endpoint. In another terminal:

```
curl http://localhost:8000/api/v1/health
```

Expected: `{"status":"ok"}`

```
curl http://localhost:8000/api/v1/health/ready
```

Expected: `{"status":"ok","checks":{"database":"ok","redis":"ok"}}`

Stop Redis (`brew services stop redis`) and call `/health/ready` again: you get status 503 and `"redis":"unavailable"`. Start it again afterwards.

Run the tests:

```
uv run pytest
```

## 3. What each file does

| File | Job |
|---|---|
| `app/main.py` | Builds the app: settings, logging, CORS, middleware, error handlers, routes. `lifespan` runs code at startup and shutdown (Starlette 1.x removed `on_startup`/`on_shutdown`). |
| `app/core/config.py` | `Settings` reads environment variables (and `.env`). In production it refuses to start with the dev JWT secret or non-HTTPS cookies. |
| `app/db/session.py` | `engine` = a pool of database connections. `get_db` gives each request its own session and always closes it. |
| `app/db/base.py` | The base class for models, plus a naming convention so every constraint gets a predictable name. |
| `app/core/redis.py` | One shared Redis client with short timeouts. |
| `app/core/middleware.py` | Gives every request an id (`X-Request-ID`) and adds security headers. |
| `app/core/logging.py` | Log format that includes the request id. |
| `app/core/errors.py` | Error classes (`NotFound`, `Conflict`, ...) and handlers that turn them into one JSON shape. Unknown errors become a plain 500 with no internal details. |
| `app/api/routes/health.py` | `/health` (alive?) and `/health/ready` (can reach DB and Redis?). |
| `app/api/router.py` | Puts every route under `/api/v1`. |

## 4. The request lifecycle

```
Browser
  -> middleware (request id, security headers, CORS)
  -> FastAPI matches the route
  -> Pydantic validates the body / query       (bad input -> 422)
  -> dependencies run: get_db, get_current_user (no/invalid token -> 401)
  -> permission check                           (not allowed -> 403)
  -> service function: business rules + database
  -> response model filters the output to JSON
  <- middleware adds headers on the way out
```

Endpoints are plain `def` (not `async def`). FastAPI runs them in a thread pool, which is correct for the synchronous SQLAlchemy + psycopg setup. Using `async def` with blocking database calls would freeze every other request.

## 5. Every error looks the same

```json
{"error": {"code": "not_found", "message": "User not found"}, "request_id": "4f1c..."}
```

The frontend only needs one way to show errors, and a user can quote the `request_id` so you can find the exact log line. Validation errors list the field and the problem but never echo the submitted value (it could be a password).

## 6. Common errors

| Symptom | Fix |
|---|---|
| `zsh: command not found: psql` | The PATH line was not loaded. Run `source ~/.zshrc` or open a new terminal. |
| `connection refused` on port 5432 | PostgreSQL is not running: `brew services start postgresql@17`. |
| `role "smartcampus" does not exist` | Run the `CREATE ROLE` command in section 1. |
| `permission denied to create extension "btree_gist"` | The database is not owned by `smartcampus`. Run `psql postgres -c "ALTER DATABASE smartcampus OWNER TO smartcampus;"` (same for `smartcampus_test`). |
| `/health/ready` returns 503 | Redis or PostgreSQL is down. `brew services list` shows which. |
| `Address already in use` | Another server is on port 8000. Stop it with Ctrl+C in its terminal. |
| Tests fail with `Tests must use a *_test database` | A safety check: tests refuse to run against your real database. |

## 7. Key concepts

- **API**: a set of URLs that accept and return JSON. The frontend never touches the database directly.
- **Environment variables / 12-factor config**: the same code runs everywhere; only the settings change. Secrets never live in git.
- **Connection pool**: opening a database connection is slow, so a few are kept open and reused.
- **Dependency injection**: an endpoint declares what it needs (`db: DbSession`, `user: CurrentUser`) and FastAPI provides it. Tests can swap these out.
- **Middleware**: code that wraps every request.
- **Liveness vs readiness**: "the process is running" vs "the process can do real work".

## 8. Interview questions

**1. Walk me through what happens when a request reaches your API.**
Middleware assigns a request id and adds security headers. FastAPI matches the route, Pydantic validates the input, dependencies give the endpoint a database session and the authenticated user, the permission check runs, then a service function applies business rules and talks to PostgreSQL. The return type filters the response. Any error is converted to one JSON format with the request id.

**2. Why are your endpoints synchronous?**
SQLAlchemy with psycopg is used in its synchronous form here because it is simpler and well understood. FastAPI runs `def` endpoints in a thread pool, so a slow query blocks only its own thread. An `async def` endpoint that made a blocking call would block the event loop and every other request with it.

**3. What does `get_db` with `yield` do?**
It is a dependency with setup and teardown. The code before `yield` opens a session; the code after runs when the request is finished, even if it failed, and closes the session. Closing returns the connection to the pool and rolls back anything not committed, so one request can never leak a half-finished transaction into another.

**4. What is the difference between `/health` and `/health/ready`?**
`/health` only proves the process answers; it is used to decide whether to restart the container. `/health/ready` also checks PostgreSQL and Redis; it is used to decide whether to send traffic to the instance. A server whose database is down should not be restarted in a loop, it should just stop receiving traffic until the database is back.

**5. How do you avoid leaking internal details in errors?**
Known errors are raised as typed exceptions with safe messages. Anything unexpected is caught by a catch-all handler that logs the full traceback server-side and returns a generic 500 with a request id. The id links the user's report to the log line without exposing stack traces, SQL or file paths.

## 9. How to explain this phase in an interview

"I started with the boring foundations on purpose: typed settings from environment variables that refuse unsafe production values, a pooled database session per request, request ids in every log line and response, one error format, and liveness and readiness endpoints. That made every later feature easier to build, debug and deploy."

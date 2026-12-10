#!/bin/bash
# One-time local setup on macOS with Homebrew. Safe to run again: every step
# checks what already exists first.
#
#   bash scripts/setup-mac.sh
#
# Installs PostgreSQL 17, Redis and Node 22, prepares the database, the backend
# and the frontend, then runs both test suites. Output is also saved to
# setup-mac.log in the project folder.

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOG="$ROOT/setup-mac.log"
PG_BIN="/opt/homebrew/opt/postgresql@17/bin"
NODE_BIN="/opt/homebrew/opt/node@22/bin"

step() { printf '\n\033[36m==> %s\033[0m\n' "$1"; }
fail() { printf '\n\033[31mSETUP FAILED: %s\033[0m\n' "$1"; exit 1; }

main() {
    step "Installing PostgreSQL 17, Redis and Node 22 with Homebrew (skipped if already installed)"
    command -v brew >/dev/null || fail "Homebrew not found"
    for formula in postgresql@17 redis node@22; do
        if brew list --versions "$formula" >/dev/null 2>&1; then
            echo "$formula already installed"
        else
            brew install "$formula" || fail "brew install $formula failed"
        fi
    done

    step "Adding PostgreSQL 17 and Node 22 to PATH in ~/.zshrc"
    touch "$HOME/.zshrc"
    for dir in "$PG_BIN" "$NODE_BIN"; do
        line="export PATH=\"$dir:\$PATH\""
        if grep -qF "$line" "$HOME/.zshrc"; then
            echo "already there: $dir"
        else
            echo "$line" >> "$HOME/.zshrc"
            echo "added: $dir"
        fi
    done
    export PATH="$PG_BIN:$NODE_BIN:$PATH"
    command -v psql >/dev/null || fail "psql not found in $PG_BIN (is postgresql@17 installed?)"

    step "Starting PostgreSQL 17 and Redis"
    # A non-zero exit here can just mean "already started"; the checks below decide.
    brew services start postgresql@17 || echo "brew reported a problem, checking PostgreSQL anyway"
    brew services start redis || echo "brew reported a problem, checking Redis anyway"

    step "Waiting for PostgreSQL"
    for _ in {1..30}; do pg_isready -q && break; sleep 1; done
    pg_isready || fail "PostgreSQL is not accepting connections"

    step "Waiting for Redis"
    for _ in {1..30}; do redis-cli ping >/dev/null 2>&1 && break; sleep 1; done
    redis-cli ping || fail "Redis is not answering"

    step "Creating the database user and databases"
    if [ "$(psql -d postgres -tAc "SELECT 1 FROM pg_roles WHERE rolname = 'smartcampus'")" = "1" ]; then
        echo "user smartcampus already exists"
    else
        psql -d postgres -c "CREATE ROLE smartcampus WITH LOGIN PASSWORD 'smartcampus' CREATEDB;" \
            || fail "could not create user smartcampus"
    fi
    for db in smartcampus smartcampus_test; do
        if [ "$(psql -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$db'")" = "1" ]; then
            echo "database $db already exists"
        else
            createdb -O smartcampus "$db" || fail "could not create database $db"
            echo "created database $db"
        fi
    done

    cd "$ROOT/backend" || fail "backend folder not found"

    step "Creating backend/.env"
    if [ -f .env ]; then
        echo ".env already exists, left unchanged"
    else
        cp .env.example .env && echo "copied .env.example to .env"
    fi

    step "Installing Python packages (uv sync)"
    uv sync || fail "uv sync failed"

    step "Applying database migrations"
    uv run alembic upgrade head || fail "migrations failed"

    step "Adding demo data"
    uv run python -m app.seed || fail "seeding failed"

    step "Running the backend tests"
    uv run pytest || fail "some backend tests failed (see above)"

    cd "$ROOT/frontend" || fail "frontend folder not found"
    step "Installing frontend packages (npm ci)"
    npm ci || fail "npm ci failed"

    step "Running the frontend tests"
    npm test || fail "some frontend tests failed (see above)"

    printf '\n\033[32mSETUP OK\033[0m\n'
    echo "Run the app (see docs/learning/phase-6.md):"
    echo "  terminal 1: cd backend   then  uv run uvicorn app.main:app --reload"
    echo "  terminal 2: cd backend   then  uv run celery -A app.tasks.celery_app worker -B --loglevel=info"
    echo "  terminal 3: cd frontend  then  npm run dev"
    echo "Then open http://localhost:5173"
}

main 2>&1 | tee "$LOG"
exit "${PIPESTATUS[0]}"

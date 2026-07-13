# GroundRAG Admin

GroundRAG Admin combines a Vue 3 RBAC management application with an explainable,
department-isolated RAG pipeline. The current branch contains the secured management
foundation; RAG migration is implemented in later vertical phases.

## Development Status

- [x] Management template imported as an independent repository
- [x] Production configuration and authentication baseline
- [ ] GroundRAG data and runtime integration
- [ ] Vue RAG workflows
- [ ] Deployment and load validation

## Current Phase

This branch is the secured management foundation. Local development runs the API and
web application as separate processes; production deployment is configured separately.

## Local Development

Install the locked backend and frontend dependencies, then run FastAPI and Vue/Vite in
separate terminals:

```sh
uv sync --frozen
cd web && pnpm install --frozen-lockfile && cd ..
```

```sh
make dev-api
```

```sh
make dev-web
```

Open http://localhost:3100. Vite listens on port `3100` and proxies relative `/api/v1`
requests to FastAPI at `http://127.0.0.1:8000`. Caddy is not installed or run for local
development.

## Production Startup

Production requires Docker with the Compose plugin. Generate a unique `SECRET_KEY` of
at least 32 characters and set the public origins explicitly. Compose reads variables
from the current shell and, when present, the untracked repository-root `.env` file.
For example:

```sh
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export CORS_ORIGINS='["https://admin.example.com"]'
export SITE_ADDRESS='https://admin.example.com'
make up
```

Do not use the weak placeholder from `.env.example` in production. `CORS_ORIGINS` is a
JSON array containing the allowed browser origin, and `SITE_ADDRESS` is the matching
public Caddy address. Although Compose has localhost defaults for these two variables,
set both for every non-local deployment.

After the services are healthy, create the first administrator. The command prompts
for a password and confirmation; passwords must contain at least 12 characters.

```sh
docker compose exec app uv run python -m app.commands.create_admin \
  --username owner --email owner@example.com
```

## Production Topology and Operations

Caddy is production-only and is built and started by Compose; it does not require a
separate host installation. The public surface exposes only ports `80` and `443` from
Caddy. FastAPI is private on the Compose network. Caddy serves the Vue application and
proxies `/api/*` requests to FastAPI.

SQLite data persists in the `app-data` named volume. Caddy certificates and runtime
state persist in `caddy-data`, and its configuration state persists in `caddy-config`.
The API provides `/api/v1/health/live` for process liveness and
`/api/v1/health/ready` for database readiness; the latter also gates Caddy startup.

Inspect service state and shut down without deleting named volumes with:

```sh
docker compose ps
make down
```

## Upstream Template Capabilities

The following capabilities describe the imported management foundation, not completed
GroundRAG integration:

- FastAPI backend with a Vue 3, Vite, and Naive UI frontend
- JWT authentication and role-based access control
- Dynamic routes plus menu-, button-, and API-level permission controls
- Backend modules for APIs, controllers, models, schemas, settings, and utilities
- Frontend modules for routing, state management, layouts, reusable components, and views

## Upstream Attribution

The management foundation was imported from
[vue-fastapi-admin](https://github.com/mizhexiaoxiao/vue-fastapi-admin). Its upstream
license is preserved in [LICENSE](./LICENSE).

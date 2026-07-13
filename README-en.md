# GroundRAG Admin

GroundRAG Admin combines a Vue 3 RBAC management application with a planned
explainable, department-isolated RAG pipeline. This branch contains the secured
management foundation. GroundRAG data and runtime integration is not yet implemented.

## Development Status

- [x] Management template imported as an independent repository
- [x] Production configuration and authentication baseline
- [ ] GroundRAG data and runtime integration
- [ ] Vue RAG workflows
- [ ] Deployment and load validation

## Requirements

- Python 3.12
- [uv](https://docs.astral.sh/uv/)
- Node.js 20 and pnpm 9
- Docker with the Compose plugin for production deployment

`pyproject.toml` and `uv.lock` are the backend dependency sources. Install the
locked backend and frontend dependencies with:

```sh
uv sync --frozen
cd web && pnpm install --frozen-lockfile && cd ..
```

## Local Development

Run FastAPI and Vue/Vite in separate terminals:

```sh
make dev-api
```

```sh
make dev-web
```

Open http://localhost:3100. Vite listens on port `3100` and proxies relative
`/api/v1` requests to FastAPI at `http://127.0.0.1:8000`. Caddy is production-only
and is not used for local development.

## Production Startup

Generate a unique `SECRET_KEY` of at least 32 characters and configure the public
origins explicitly. Compose reads variables from the current shell and, when
present, the untracked repository-root `.env` file.

```sh
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export CORS_ORIGINS='["https://admin.example.com"]'
export SITE_ADDRESS='https://admin.example.com'
make up
```

Never use the placeholder from `.env.example` in production. `CORS_ORIGINS` must
be a JSON array of allowed browser origins, and `SITE_ADDRESS` must be the matching
public Caddy address.

There are no default administrator credentials. After the services are healthy,
create the first administrator with the explicit bootstrap command below. It
prompts for a password and confirmation; passwords must contain at least 12
characters.

```sh
docker compose exec app uv run python -m app.commands.create_admin \
  --username owner --email owner@example.com
```

## Production Topology and Operations

Caddy serves the Vue application and proxies `/api/*` requests. Only Caddy exposes
ports `80` and `443`; FastAPI is private on the Compose network. SQLite data is
stored in the `app-data` volume. Caddy state is stored in `caddy-data` and
`caddy-config`.

The API exposes `/api/v1/health/live` for process liveness and
`/api/v1/health/ready` for database readiness. Inspect or stop the deployment
without deleting named volumes with:

```sh
docker compose ps
make down
```

## Foundation Capabilities

- FastAPI backend with a Vue 3, Vite, and Naive UI frontend
- JWT authentication and role-based access control
- Dynamic routes and menu-, button-, and API-level permission controls
- Versioned database migrations and production health checks

These are management-foundation capabilities, not a completed RAG product.

## Upstream Attribution

The management foundation was imported from
[vue-fastapi-admin](https://github.com/mizhexiaoxiao/vue-fastapi-admin). Its upstream
license is preserved in [LICENSE](./LICENSE).

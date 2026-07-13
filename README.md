# GroundRAG Admin

GroundRAG Admin combines a Vue 3 RBAC management application with an explainable,
department-isolated RAG pipeline. The current branch contains the secured management
foundation; RAG migration is implemented in later vertical phases.

## Development Status

- [x] Management template imported as an independent repository
- [ ] Production configuration and authentication baseline
- [ ] GroundRAG data and runtime integration
- [ ] Vue RAG workflows
- [ ] Deployment and load validation

## Current Phase

This branch is the secured management foundation. Local development runs the API and
web application as separate processes; production deployment is configured separately.

## Local Development

Run the FastAPI backend and Vue/Vite frontend in separate terminals:

```sh
make dev-api
```

```sh
make dev-web
```

Open http://localhost:3100. Vite proxies relative `/api/v1` requests to FastAPI on
`http://127.0.0.1:8000`. Caddy is not used locally.

## Production Startup

Production requires an operator-provided secret of at least 32 characters. Set it in
the shell or in an untracked `.env` file before starting the topology:

```sh
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
make up
```

`CORS_ORIGINS` defaults to `["http://localhost"]` and `SITE_ADDRESS` defaults to
`http://localhost`; override them for the deployed public origin. The app applies the
versioned Aerich migrations during startup and stores SQLite data in the `app-data`
volume.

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

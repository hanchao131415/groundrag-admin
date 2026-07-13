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

This branch is the secured management foundation. Verified local development and
production deployment commands will be added by Tasks 7-8; until then, this README
intentionally does not publish startup or deployment commands.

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

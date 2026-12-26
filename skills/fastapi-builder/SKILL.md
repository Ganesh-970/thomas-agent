---
name: fastapi-builder
description: Build clean, tested, production-ready FastAPI + SQLite + Pydantic REST APIs following local-first security best practices.
---

# FastAPI Builder Skill

1. Design typed Pydantic request/response models with explicit validation limits.
2. Use parameterized SQLite queries (`?` placeholders — never f-strings) with WAL mode and idempotent schema initialization.
3. Add `/api/health`, explicit CORS origins (never wildcard `*` in authenticated apps), and consistent HTTP status codes.
4. Write `pytest` tests covering happy paths, 404/400 validation errors, and persistence roundtrips.
5. Run syntax checks (`py_compile`), `ruff`, and `pytest` before finishing.

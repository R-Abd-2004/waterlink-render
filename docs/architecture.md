# Render architecture — proposed until deployment is verified

```mermaid
flowchart TD
  U[Mobile / Desktop browser] -->|HTTPS| E[Render public endpoint]
  E --> W[Gunicorn WSGI web service]
  W --> B[Python REST API]
  B -->|Private database URL| D[(Render PostgreSQL)]
  W --> L[Render logs and metrics]
  G[GitHub repository] -->|Build / deploy| W
  Y[render.yaml Blueprint] --> W
  Y --> D
```

The browser loads the frontend from the same web service as the API, so no separate frontend deployment or cross-origin configuration is required. Local mode uses the same Python routes with SQLite and a loopback-only HTTP server.

The managed database outlives application restarts while the database instance remains active. One-time transactional seeding uses a PostgreSQL advisory lock and metadata marker. Public health checks query the database but return no database credentials.

Local checks were executed with SQLite; actual cloud database connectivity, persistence, live monitoring and mobile/offline tests are remaining acceptance items. This is PaaS rather than the former AWS FaaS design.

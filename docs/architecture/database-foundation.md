# Database foundation

## Components

- **Docker image:** a versioned template containing PostgreSQL 16 and pgvector
  0.8.7. Compose uses the pinned
  `pgvector/pgvector:0.8.7-pg16-bookworm` image instead of a moving `latest`
  tag.
- **Container:** the running PostgreSQL instance created from that image.
- **PostgreSQL:** the relational database for structured application data and
  SQL queries.
- **pgvector:** a PostgreSQL extension that adds vector types and similarity
  search. It complements PostgreSQL; it does not replace relational database
  features or run as a separate service.
- **Docker volume:** `postgres_data` stores the database files outside the
  container's writable filesystem. Recreating or stopping the container does
  not remove this named volume, so normal `docker compose down` preserves data.

## Configuration and network access

Compose reads `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, and
`POSTGRES_PORT` from the local `.env` file. `.env.example` documents the
required names with a placeholder password; `.env` is ignored by Git and must
contain a locally chosen password. Compose fails with a clear message if a
required variable is missing.

The host port maps to `127.0.0.1`, not all host interfaces. This keeps the
development database reachable from the local machine without exposing it to
other network interfaces.

## Initialization

On the first initialization of an empty data volume, the PostgreSQL image
runs `infra/postgres/init/001_enable_pgvector.sql` from
`/docker-entrypoint-initdb.d/`. The directory is mounted read-only and the
script enables the extension in the configured database. Initialization
scripts are not rerun when an existing database volume is reused.

# Deployment

`compose.yaml` runs the whole app on one Linux server: PostgreSQL with pgvector, Redis, the API, the web app, and Caddy, which gets the HTTPS certificate. Only Caddy can be reached from outside.

**No public copy exists yet.** The stack was built and run on a development machine with HTTPS on `localhost`. A real domain and certificate have not been tried.

## What you need

- A Linux server with Docker and at least 4 GB of memory (an estimate; the smallest size that works was not measured)
- A domain name that points to it
- Ports 80 and 443 open

## Start it

```bash
git clone https://github.com/mbeeler-dev/nexus-ai-business-intelligence-platform.git
cd nexus-ai-business-intelligence-platform
scripts/server-env.sh nexus.example.com you@example.com   # your domain, and the owner's sign-in
docker compose up --build --detach --wait --wait-timeout 300
```

The first start creates the demo company, trains its models and runs the fixed test. In testing this took about 30 seconds after the images were built.

Open the domain. Visitors can press **Explore the demo** without an account. They can only read, and they never reach an AI model, so they can't spend your budget. The owner signs in with the email you gave and `NEXUS_ADMIN_PASSWORD` from `.env`.

AI models and services are set up as in the [README](../README.md), in the same `.env`. Run `docker compose up --detach` afterwards. For Google services, the redirect address is `https://<your domain>/api/v1/integrations/oauth/callback`.

## Update it

```bash
git pull
docker compose up --build --detach --wait
```

Database changes are applied when the API starts. Make a backup first.

## Back up and restore

Keep a copy of `.env` with the backups, in a safe place. Without its `NEXUS_ENCRYPTION_KEY`, the keys of connected services can't be read.

```bash
docker compose exec -T db pg_dump -U nexus -Fc nexus > nexus.dump
```

To restore into an empty installation, stop the API and replace the database. **This deletes what the database holds now.**

```bash
docker compose stop api
docker compose exec -T db psql -U nexus -d postgres -c "drop database nexus" -c "create database nexus"
docker compose exec -T db psql -U nexus -d postgres -c "create role nexus_app nologin"   # an error that it exists is fine
docker compose exec -T db pg_restore -U nexus -d nexus --exit-on-error < nexus.dump
docker compose up --detach --wait
```

## Using a hosted database

Remove the `db` service and set `NEXUS_DATABASE_URL` for the API. The account needs to own the database and be allowed to create roles, because requests switch to a limited role called `nexus_app`. If the account can't create extensions, ask the provider to turn on `vector` first. This was tested with an ordinary PostgreSQL 17 account, not with a specific provider.

## Limits

- Run one API container. Agents and workflows run inside it.
- There is no monitoring or alerting. `docker compose logs api` shows one JSON line per request, with an id that error messages also show.
- Updating stops the app for a few seconds.

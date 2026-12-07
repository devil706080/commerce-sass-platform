# Local Setup Runbook

# Part H — Local Setup Runbook

# Local setup runbook

The canonical setup steps, role boundaries and destructive commands are in `docs/architecture/PHASE_1_LOCAL_FOUNDATION.md`.

## Quick start (PowerShell)

If this folder came from a ZIP and is not yet a Git repository, run `git init` once first. Do not run it again inside an existing repository.

```powershell
python .\scripts\bootstrap_local.py
git check-ignore .env infra/local/secrets/redis.conf
docker compose -f .\infra\local\compose.yaml config --quiet
docker compose -f .\infra\local\compose.yaml up -d postgres redis mailpit
docker compose -f .\infra\local\compose.yaml ps
```

Open Mailpit at `http://127.0.0.1:8025`. PostgreSQL is `127.0.0.1:5432` and Redis is `127.0.0.1:6379`.

## Optional local operator console

After the Phase 1B database migrations have been approved and applied, generate only missing local identity values and start the selected profiles:

```powershell
python .\scripts\bootstrap_identity.py
docker compose --env-file .env -f .\infra\local\compose.yaml --profile identity --profile platform-control --profile platform-console up -d --build
```

Open `http://localhost:3000` and use `LOCAL_OPERATOR_EMAIL` / `LOCAL_OPERATOR_PASSWORD` from the ignored `.env`. Do not paste them into source code, Postman collections, chat or logs. Keycloak runs at `http://localhost:8080` in development mode and the API at `http://localhost:8000`.

No separate migration command is required for ordinary restarts after Alembic reports revision `003_audit_actor`. Never run migrations with the API runtime or bootstrap administrator identity.

## Troubleshooting checklist

1. `docker version` fails: start Docker Desktop and wait until the Linux engine is running.
2. `docker compose config` fails with a missing variable: run `python scripts/bootstrap_local.py` and confirm `.env` exists in repository root.
3. Port is already allocated: change the corresponding host port in ignored `.env`, then recreate that service.
4. PostgreSQL init role script did not rerun: init scripts execute only on an empty data volume; use a reviewed migration or deliberately reset disposable data with `docker compose ... down -v`.
5. Mailpit is empty: configure the application SMTP host as `mailpit`, port `1025` from a container; from host use `127.0.0.1:1025`.
6. Never fix a credential error by using `local_bootstrap_admin` in an application. Identify the intended runtime/migrator/worker/provisioner identity instead.

## Verification record

Record date, Docker/Compose versions, command output, role checks and any port changes here. Do not record passwords or tokens.

| Check | Result | Date / notes |
|---|---|---|
| Docker Engine | Running; Compose reports services healthy | 2026-11-16 |
| Compose config | Passed using `--env-file .env` | 2026-11-16 |
| PostgreSQL healthy | PostgreSQL 18.7; socket connection to `platform_control` succeeded | 2026-11-16 |
| PostgreSQL roles | All four intended roles exist and authenticate over TCP; database and public schema owned by migrator | 2026-11-16 |
| PostgreSQL privileges | Runtime, migrator and worker can connect; runtime has schema USAGE but not CREATE; PUBLIC has neither database CONNECT nor TEMPORARY | 2026-11-16 |
| Redis healthy | Authenticated PING returned PONG | 2026-11-16 |
| Mailpit UI | HTTP 200 on localhost:8025; no external email sent | 2026-11-16 |
| Port bindings | PostgreSQL 5432, Redis 6379, Mailpit 1025 and 8025 bound to 127.0.0.1 | 2026-11-16 |
| Git ignores secrets | `.env` and `infra/local/secrets/redis.conf` ignored | 2026-11-16 |
| Local operator authentication | Keycloak Authorization Code + PKCE, issuer/audience/role checks and authorized tenant API passed | 2026-11-17 |
| Platform console | Production image built; localhost:3000 returned HTTP 200 | 2026-11-17 |
| Provisioning migration | Alembic `006_provisioning_jobs` applied by `platform_control_migrator` | 2026-11-17 |
| Lifemac fixture databases | Catalogue and Inventory migrations reached `MIGRATED`/`PASSED`; Lifemac was activated through the authenticated console | 2026-11-17 |
| Tenant/service isolation | Catalogue runtime was denied connection to Inventory; PUBLIC CONNECT and TEMPORARY are revoked | 2026-11-17 |
| Provisioner role repair | Repaired idempotent tenant-owner `SET ROLE` handling; LLPPharma Identity, Catalogue, Inventory and Media infrastructure jobs reached `INFRASTRUCTURE_READY` | 2026-11-23 |
| LLPPharma tenant migrations | Identity, Catalogue, Inventory and Media schemas migrated and their readiness smoke checks passed | 2026-11-23 |
| Control-plane regression tests | PostgreSQL-backed control-plane suite passed: 37 tests; one upstream Starlette/httpx deprecation warning | 2026-11-23 |
| Pricing provisioning | Revision `018_pricing_service`; two tenant schemas migrated/smoke-passed with cross-schema denial; Pricing health `ok` on 127.0.0.1:8060 | 2026-12-01 |

## Local provisioning worker

The HTTP API never receives worker or database-provisioner credentials. Start the isolated worker with:

```powershell
docker compose --env-file .env -f .\infra\local\compose.yaml --profile provisioning up -d --build platform-provisioner
```

Schema changes remain an explicit operation. Run the reviewed control-plane migrations only through the dedicated migrator service:

```powershell
docker compose --env-file .env -f .\infra\local\compose.yaml --profile migration run --rm --build platform-control-migrate
```

The provisioning worker creates infrastructure only. Apply reviewed tenant-service migrations through the dedicated `platform-service-migrate` job; it migrates the Identity, Catalogue, Inventory, and Media schemas using their generated tenant migrator roles, then records the migration and smoke-check status. Local generated service credentials are held in the `provisioned_secrets` Docker volume; the control database stores only `local-volume://...` references.

If a historical local run shows `PROVISIONING_FAILED` with no schema records, rebuild the provisioning worker before retrying the job. The worker temporarily receives only the PostgreSQL `SET ROLE` capability needed to create the generated tenant database and schema, then revokes that membership and its tenant-database connection immediately afterwards. Do not replace this with a bootstrap-administrator application connection.

Run the tenant-service migration job only after reviewing and approving schema changes:

```powershell
docker compose --env-file .env -f .\infra\local\compose.yaml --profile service-migration run --rm --build platform-service-migrate
```

PowerShell sessions with Docker's user installation may need a fresh PATH. Because the Compose file is in `infra/local`, use `docker compose --env-file .env -f .\infra\local\compose.yaml` from the repository root. The control-plane local exit gate is complete; production identity hardening, external domain verification, backups, and monitoring remain future work.

## Purchasing MVP on the provisioned local stack

Run these commands from the repository root. Use `start` to bring existing
containers back after they have stopped. It reuses the existing containers and
volumes.

```powershell
$composeArgs = @('compose', '--env-file', '.env', '-f', 'infra/local/compose.yaml', '--profile', '*')
docker @composeArgs config --quiet
docker @composeArgs ps
# If the existing purchasing stack is stopped
docker @composeArgs start postgres redis keycloak platform-control identity-access identity-config-sync catalogue media pricing inventory cart orders checkout storefront tenant-admin platform-console
```

Before recreating a purchasing container, verify that the ignored local `.env`
contains `STOREFRONT_CART_ENABLED=true` and
`STOREFRONT_CHECKOUT_ENABLED=true`. Set `CHECKOUT_COD_TENANT_IDS` to a JSON array
of approved local tenant UUIDs. Keep the existing `ORDERS_CHECKOUT_TOKEN` shared
by Checkout, Orders, and the Control Plane. Use `config --quiet` when checking
Compose so credentials stay out of the terminal output. If the cart or checkout
page returns 404 immediately after recreation, check the storefront flags and
the requested tenant hostname first. If checkout can quote but cannot confirm,
check the Orders and Checkout health and the shared credential configuration.
Ordinary container starts require no schema changes.

| Tenant | Storefront | Tenant admin |
| --- | --- | --- |
| Lifemac | [Storefront](http://lifemac.localhost:3002) | [Admin](http://admin.lifemac.localhost:3001) |
| LLP | [Storefront](http://llp.localhost:3002) | [Admin](http://admin.llp.localhost:3001) |

For the walkthrough, sign in with a customer enrolled in the selected tenant.
Add a demo item and save a different item for later. Check that the Delivery
step shows the expected quantity and free delivery. Return to Cart before
confirmation and verify both lists are still present. Confirm COD and check
that the purchased item leaves Cart while the saved item remains. Each
confirmation consumes local demo stock. In the corresponding admin portal,
open Orders and verify packing, dispatch, delivery, and cash collection after
delivery. A staff account enrolled in only one tenant should be denied on the
other tenant host.

### Day 7 verification record

| Check | Result on 2026-12-07 |
| --- | --- |
| Compose and container status | Configuration parsed. All 18 expected local containers were running, including healthy PostgreSQL, Redis, Mailpit, Control Plane, Identity, Cart, Checkout, and Orders. |
| HTTP smoke checks | 23 passed. Both tenants served storefront, catalogue, cart, checkout, and admin pages. Tenant catalogue results excluded the other tenant's demo items. Both admin Orders routes returned 401 without authentication, and an unknown storefront hostname returned 404. |
| Configuration on recreation | The two COD tenants, storefront flags, and shared Checkout credential were persisted to the ignored local `.env`. Resolved Compose configuration matched the running settings. |
| End-to-end acceptance evidence | Day 5 browser flow confirmed by the user. Live COD, cart persistence, fulfilment, cash collection, tenant denial, and stock-conflict recovery verified through the deployed APIs across Days 5 and 6. |

---

# budgeting-app

A personal budgeting API for tracking accounts, categories, transactions and budgets, built with FastAPI and deployed to AWS Lambda behind API Gateway, with Aurora PostgreSQL and Cognito. It is a learning project for one developer, focused on the AWS serverless stack and modern Python. Web and mobile clients are planned.

## Tech stack

- **Language:** Python 3.12
- **API:** FastAPI, Pydantic v2, pydantic-settings, Mangum (ASGI-to-Lambda adapter)
- **Database:** PostgreSQL 16 (Docker Compose locally, Aurora Serverless v2 on AWS), psycopg 3
- **ORM and migrations:** SQLAlchemy 2.x, Alembic
- **Infrastructure:** AWS CDK (Python), Lambda (container image), API Gateway HTTP API, Aurora Serverless v2, Cognito user pools
- **Tooling:** uv, pytest, httpx, ruff, mypy, Faker (seed data)

## Architecture

The FastAPI app is infrastructure-agnostic. It runs under uvicorn locally, and inside Lambda through Mangum. Three CDK stacks deploy it.

- **`AuthStack`:** a Cognito user pool and a public app client.
- **`DbStack`:**
  - A VPC with isolated subnets and no NAT gateway.
  - An Aurora Serverless v2 cluster that can pause to 0 ACU.
  - A Data API custom resource that creates the application's database user.
- **`ApiStack`:**
  - The API Lambda, plus a migration Lambda that runs Alembic before each API update, using a CDK Trigger.
  - An HTTP API with a Cognito JWT authorizer on every route except `GET /health`.

API Gateway verifies the token. The app reads the verified claims from the Lambda event and maps the Cognito `sub` to a row in `users`, creating it on the first request.

```mermaid
flowchart LR
    Client -->|"Bearer ID token"| APIGW["API Gateway HTTP API<br/>JWT authorizer"]
    APIGW -->|verified claims| API["Lambda: FastAPI + Mangum"]
    Cognito["Cognito user pool<br/>(AuthStack)"] -.->|issuer and JWKS| APIGW
    API -->|"IAM auth token, TLS"| DB[("Aurora Serverless v2<br/>PostgreSQL 16")]
    Migrate["Lambda: Alembic migrations<br/>(CDK Trigger)"] --> DB
    subgraph VPC["VPC, isolated subnets (DbStack)"]
        API
        Migrate
        DB
    end
```

## Key design decisions

The full log is in [docs/DECISIONS.md](docs/DECISIONS.md). The main ones:

- **Five-table PostgreSQL schema.** The tables are `users`, `accounts`, `categories`, `transactions` and `budgets`. Every owned table has a `user_id` foreign key with `ON DELETE CASCADE`, and soft references such as `transactions.category_id` use `ON DELETE SET NULL`. Primary keys are UUIDs, and money is `Numeric(12, 2)` / `Decimal`, never float. The details are in [docs/DATA_MODEL.md](docs/DATA_MODEL.md).
- **Multi-tenant isolation in one access layer.**
  - Routers never take `user_id` from the request. It comes from the `get_current_user_id` dependency.
  - Single-row reads, updates and deletes all go through `get_for_user` in `apps/api/app/crud.py`, which filters by both the row ID and `user_id`. List endpoints filter by `user_id` in the query.
  - Another user's row returns 404, not 403, so its existence isn't revealed.
  - `tests/test_crud.py` checks this for each of the four owned models, and each router's test file checks it again through the HTTP API.
- **Least-privilege IAM.**
  - The Lambdas connect to Aurora with short-lived IAM auth tokens, as a dedicated `budgeting_app` database user, so no database password is stored for the app. Their IAM grant is `rds-db:connect` for that one database user.
  - The security group lets only the Lambda functions reach the cluster's port.
  - The custom resource that creates the database user may call the Data API only on that cluster.
  - Deploys run through an assume-role-only CLI identity rather than an administrator key.
- **Authentication at the edge.** API Gateway validates Cognito JWTs before Lambda runs. The app accepts only ID tokens (`token_use == "id"`). The local dev-user fallback runs only when `ENVIRONMENT=local` and no Lambda event is present.
- **Cost-aware dev environment.** The setup has no NAT gateway, and Aurora can pause to 0 ACU. RDS Proxy was evaluated, then left out: [DECISION 018](docs/DECISIONS.md).

## Getting started

Prerequisites: Python 3.12, [uv](https://docs.astral.sh/uv/), and Docker Desktop. To deploy, you also need Node.js, the AWS CDK CLI and the AWS CLI. Windows setup notes are in [docs/SETUP.md](docs/SETUP.md).

Environment variables are read from `apps/api/.env`. Copy `apps/api/.env.example` to start.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | SQLAlchemy URL, `postgresql+psycopg://...` (local credentials are in `docker-compose.yml`) |
| `ENVIRONMENT` | `local` enables the dev-user fallback; the deployed Lambda uses `dev` |
| `DB_IAM_AUTH` | `true` makes the app connect with RDS IAM auth tokens (set by CDK in AWS) |
| `TEST_DATABASE_URL` | Optional; defaults to the local `budgeting_test` database |

```powershell
docker compose up -d                 # Postgres 16 on localhost:5432
cd apps\api
uv sync                              # install dependencies
uv run alembic upgrade head          # apply migrations
uv run python scripts/seed.py        # optional: Faker seed data for the dev user
uv run uvicorn app.main:app --reload # API at http://127.0.0.1:8000, docs at /docs
```

To deploy, run these from `infra/cdk`, inside its own pip-managed virtual environment (`requirements.txt` and `requirements-dev.txt`):

- `cdk synth` builds the templates.
- `cdk deploy --all` creates real, billed AWS resources, so destroy them with `cdk destroy --all` when you're finished.

## Testing

The API tests run against a real Postgres database called `budgeting_test`, in the same container as the dev database. Create it once:

```powershell
docker compose exec postgres createdb -U budgeting budgeting_test
```

Then run the suite:

```powershell
cd apps\api
uv run pytest
```

There are 42 tests. Each one runs inside a transaction that is rolled back afterwards. Lint and type checks are `uv run ruff check .` and `uv run mypy app`.

The CDK stacks have 16 template-assertion tests. Run them from `infra/cdk` with `python -m pytest`.

## Project status

This project is in progress. The detailed checklist is in [PROGRESS.md](PROGRESS.md).

Built:

- Data model, Alembic migrations, Pydantic schemas, CRUD endpoints for all four entities, a seed script and the pytest suite.
- AWS infrastructure in CDK: VPC, Aurora Serverless v2, the Lambda container image, the HTTP API, and migrations run on deploy. It has been deployed and verified end to end.
- A Cognito user pool and app client, deployed.
- A JWT authorizer and claims-based user resolution. These pass the unit tests but have not yet been verified in a deployment.

Planned:

- Web frontend (Next.js). `apps/web` is empty.
- Mobile app (Expo). `apps/mobile` is empty.
- A shared TypeScript package. `packages/shared` is empty.
- Analytics endpoints using pandas.
- Plaid bank connectivity (sandbox).
- CI/CD with GitHub Actions, and observability.

## Project structure

```text
apps/api/        FastAPI backend: app/, Alembic migrations, tests, Dockerfile
apps/web/        Next.js web client (not started)
apps/mobile/     Expo mobile client (not started)
packages/shared/ Shared TypeScript types and API client (not started)
infra/cdk/       AWS CDK app: AuthStack, DbStack, ApiStack, and template tests
docs/            Decisions log, data model, setup, style and review notes
docker-compose.yml  Local PostgreSQL 16
```

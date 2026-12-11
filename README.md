# AI Cost Tracker

See how much your team spends on AI APIs each day, by model, and get a Slack
alert when a day goes over budget.

- **App:** Python, FastAPI, SQLAlchemy, Postgres, Chart.js dashboard
- **Data source:** Anthropic Usage and Cost Analytics API (more providers later), or
  a built-in `mock` provider with demo data
- **Hosting:** Azure Container Apps + Azure Database for PostgreSQL, set up with Terraform,
  sized for the Azure free account
- **CI/CD:** GitHub Actions: test, build image, Terraform, deploy (OIDC, no stored Azure passwords)

```
 GitHub push ──► CI (ruff, pytest, docker build) ──► ghcr.io image
                                                        │
                         Deploy workflow (OIDC) ◄───────┘
                                │
      ┌──────────── Azure resource group rg-aicost ────────────┐
      │  Container App "aicost-web"  ──►  PostgreSQL Flexible  │
      │  Container Apps Job "aicost-sync" (hourly) ──┘  ▲      │
      │        │                                            │
      │        └──► Anthropic cost API, Slack alerts        │
      │  Log Analytics · Azure budget alert                 │
      └─────────────────────────────────────────────────────┘
```

## Project layout

| Path | What it is |
|---|---|
| `app/` | FastAPI app (`main.py`), sync job (`sync.py`), cost providers (`providers/`) |
| `tests/` | pytest tests |
| `Dockerfile` | Multi-stage: `test` stage runs lint and tests; `runtime` is the deployed image |
| `docker-compose.yml` | Local Postgres + app |
| `infra/terraform/` | All Azure resources |
| `scripts/bootstrap-azure.sh` | One-time Azure setup: state storage + GitHub OIDC identity |
| `.github/workflows/` | `ci.yml`, `deploy.yml`, `infra.yml` |

## Run it locally

You need Docker Desktop.

```bash
cp .env.example .env            # optional; defaults use demo data
docker compose up --build -d    # Postgres + app
docker compose run --rm sync    # fetch costs once
```

Open http://localhost:8000. Stop with `docker compose down` (add `-v` to delete the database).

Run lint and tests the same way CI does:

```bash
docker build --target test .
```

To use real data, set `COST_PROVIDER=anthropic` and `ANTHROPIC_ADMIN_KEY=sk-ant-admin...`
in `.env`. An Admin API key is created by an organization admin in the Claude Console;
a normal API key won't work.

## Deploy to Azure (free account)

You run steps 1–6 once. After that, every push to `main` deploys automatically.

### 1. Push to GitHub

Create a repository on GitHub (e.g. `ai-cost-tracker`), then commit and push this folder
with Sourcetree. Include `infra/terraform/.terraform.lock.hcl`, which pins the provider versions.

The **CI** workflow runs and pushes the image to `ghcr.io/<you>/ai-cost-tracker`.
Check the **Actions** tab: it must be green before step 5.

### 2. Let Azure pull the image

Pick one:

- **Public image (simplest):** GitHub > your profile > **Packages** > `ai-cost-tracker` >
  **Package settings** > Change visibility > Public. The code stays private if the repo is.
- **Private image:** create a classic personal access token with only `read:packages`,
  and save it as the repository secret `GHCR_READ_TOKEN` (step 4).

### 3. Run the bootstrap script in Azure Cloud Shell

In the Azure portal, open **Cloud Shell** (the `>_` icon), choose **Bash**. If it asks
about storage, choose "No storage account required" (free). Then:

```bash
git clone https://github.com/<you>/ai-cost-tracker.git   # private repo: use the Upload button instead
cd ai-cost-tracker
bash scripts/bootstrap-azure.sh <you>/ai-cost-tracker centralindia
```

`<you>/ai-cost-tracker` must match the GitHub owner/repo exactly, including capital
letters. Pick any region near you, for example `centralindia`, `eastus` or `westeurope`.

At the end it prints five values for the next step.

### 4. Configure the GitHub repository

**Settings > Secrets and variables > Actions**

Variables tab:

| Name | Value |
|---|---|
| `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `TFSTATE_RESOURCE_GROUP`, `TFSTATE_STORAGE_ACCOUNT` | printed by the bootstrap script |
| `BUDGET_ALERT_EMAIL` | optional: your email, for the Azure budget alert |

Secrets tab:

| Name | Required? | Value |
|---|---|---|
| `DASHBOARD_PASSWORD` | yes | 12+ characters; the dashboard login is `admin` / this |
| `GHCR_READ_TOKEN` | if the image is private | token from step 2 |
| `ANTHROPIC_ADMIN_KEY` | no | `sk-ant-admin...`; without it the app shows demo data |
| `SLACK_WEBHOOK_URL` | no | Slack incoming webhook for budget alerts |

**Settings > Environments > New environment** named `production`. Optionally add yourself
as a required reviewer, so infrastructure changes and deploys wait for your approval.

### 5. Create the infrastructure

**Actions > Infrastructure > Run workflow.** It runs `terraform plan` and `apply`.
The first run takes about 10–15 minutes (Postgres is the slow part). The run summary
shows the dashboard URL.

### 6. Turn on automatic deploys

Add the repository variable `AZURE_DEPLOY_ENABLED` = `true`.

From now on: push to `main` → **CI** (lint, test, build, push image) → **Deploy** (update
the web app and sync job to the new image, then check `/healthz`).

## Day-to-day

| I want to... | Do this |
|---|---|
| Change the app | Push to `main`; CI and Deploy run |
| Change Azure resources | Edit `infra/terraform/`, open a PR (shows the plan), merge, then run **Infrastructure** |
| Redeploy now | **Actions > Deploy > Run workflow** |
| Roll back | `az containerapp update -n aicost-web -g rg-aicost --image ghcr.io/<you>/ai-cost-tracker:sha-<old-commit>` |
| Run a sync now | `az containerapp job start -n aicost-sync -g rg-aicost` |
| See logs | Portal > `aicost-web` > **Log stream**, or `az containerapp logs show -n aicost-web -g rg-aicost --follow` |
| Change a secret | Update it in GitHub, then run **Infrastructure** |

## What it costs

| Resource | Free account |
|---|---|
| Container Apps (web + hourly job) | Monthly free grant (180k vCPU-seconds, 2M requests). The web app scales to zero when idle. |
| PostgreSQL Flexible Server B1ms, 32 GB | Free for 12 months (750 hours/month) |
| Log Analytics | 5 GB/month free; capped at 0.15 GB/day |
| Terraform state storage | A few cents a month at most |
| GitHub Actions + ghcr.io | Free for public repos; 2,000 minutes/month for private |

Set `BUDGET_ALERT_EMAIL` so Azure emails you if spending starts. When the 12 months of free
Postgres end, it costs about USD 13–15 per month. Delete everything with:

```bash
az group delete -n rg-aicost --yes
az group delete -n rg-aicost-tfstate --yes
```

## Security notes

- GitHub signs in to Azure with **OIDC**: no client secret exists to leak. The identity has
  Contributor on `rg-aicost` only.
- App secrets (DB URL, API keys) are **Container App secrets**, not plain env vars or code.
- The dashboard is behind HTTP Basic auth over HTTPS. `/healthz` stays open for health probes.
- Postgres uses the "Allow Azure services" firewall rule, so that the Container App can reach
  it without a paid virtual network. This lets any Azure resource try to connect (password and
  TLS still required). For production, move to VNet integration and a private endpoint.

## Troubleshooting

- **`LocationIsOfferRestricted` or a quota error for Postgres:** free subscriptions can't create
  Postgres in some regions. Delete both resource groups, re-run the bootstrap script with
  another region, then run Infrastructure again.
- **`AADSTS70021: No matching federated identity record`:** the repo name passed to the
  bootstrap script doesn't exactly match GitHub's (check capital letters), or the job isn't
  using the `production` environment.
- **Container App can't pull the image:** make the ghcr.io package public, or set
  `GHCR_READ_TOKEN` and run Infrastructure again.
- **Dashboard is slow to open the first time:** the app scaled to zero; the first request
  starts it (about 10–20 seconds).
- **Dashboard shows no data:** the sync job runs on the hour. Start one now
  (see Day-to-day). Anthropic cost data can lag 4–24 hours.

## Next steps (good DevOps practice)

- Add an image vulnerability scan (Trivy) to CI
- Add Alembic for database migrations instead of `create_all`
- Add a staging environment (a second Terraform workspace or variable set)
- Add more providers in `app/providers/` (OpenAI, Azure OpenAI, cloud GPU bills)

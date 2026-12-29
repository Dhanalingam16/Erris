# Erris

**Application Error Intelligence & AI-Assisted Debugging Platform**

Erris captures runtime exceptions from Node.js, Browser, and Next.js applications, groups them into actionable issues, provides a developer dashboard with stack traces and release correlation, and exposes diagnostics to AI coding assistants via MCP and an integrated AI debugging engine.

See [docs/architecture.md](docs/architecture.md) for system architecture, event contracts, and database design.

---

## Developer Quick Start (Public Beta Onboarding)

### 1. Start Erris Locally
```bash
cp .env.example .env
docker compose up -d
cd services/api && uv run alembic upgrade head
```
Start the API, Worker, and Dashboard in separate terminals:
```bash
# Terminal 1: FastAPI backend (http://localhost:8000)
cd services/api && uv run uvicorn app.main:app --port 8000

# Terminal 2: Async Redis stream worker
cd services/worker && uv run python -m worker.main

# Terminal 3: Next.js dashboard (http://localhost:3000)
cd apps/dashboard && pnpm dev
```

### 2. Create Account, Organization & Project
1. Open `http://localhost:3000` and sign up at `/signup`.
2. Complete `/onboarding` to create your organization and first project.
3. Copy the generated `erris_live_...` project ingest key (shown once).

### 3. Install & Configure `@erris/sdk`
```bash
npm install @erris/sdk
```
```ts
import { init, captureException, addBreadcrumb, flush } from "@erris/sdk";

init({
  apiKey: process.env.ERRIS_API_KEY!,
  endpoint: "http://localhost:8000",
  environment: "production",
  release: "1.0.0",
});

addBreadcrumb({ category: "checkout", message: "Submitting order" });

try {
  throw new Error("Payment gateway timeout for user@example.com");
} catch (err) {
  captureException(err, { route: "/api/checkout" });
}

await flush();
```

### 4. View, Investigate & Connect MCP
1. Open your project in the dashboard (`http://localhost:3000`) to inspect the grouped issue, stack trace, sanitized breadcrumbs, and release.
2. Click **Run AI Investigation** on the issue detail page (requires `LLM_API_KEY`).
3. Connect an AI coding assistant via **Erris MCP** (`services/mcp`):
   ```json
   {
     "mcpServers": {
       "erris": {
         "command": "python",
         "args": ["-m", "erris_mcp.server"],
         "env": {
           "ERRIS_API_URL": "https://erris.example.com",
           "ERRIS_API_TOKEN": "<user_jwt_token>"
         }
       }
     }
   }
   ```

---

## Production Deployment

### Recommended Architecture
- Single VM or container host running `infrastructure/deployment/docker-compose.prod.yml` (Caddy HTTPS reverse proxy, FastAPI API, async Worker, Next.js Dashboard, PostgreSQL 16, Redis 7) — or managed PostgreSQL/Redis with the same containers.
- Estimated baseline for controlled public beta: 2 vCPU, 4 GB RAM, 40 GB SSD (\$20–40/mo).

### Deploy Steps
1. Configure production `.env` (must set `ERRIS_ENV=production`, strong `JWT_SECRET_KEY` >= 32 chars, `API_KEY_PEPPER` >= 16 chars, `POSTGRES_PASSWORD`, `ERRIS_DOMAIN`, `NEXT_PUBLIC_API_URL`, and `CORS_ORIGINS`).
2. Start services with TLS:
   ```bash
   docker compose -f infrastructure/deployment/docker-compose.prod.yml up -d --build
   docker compose -f infrastructure/deployment/docker-compose.prod.yml exec -T api alembic upgrade head
   ```

### External Credentials Required for Optional Features
- **AI Debugging:** `LLM_API_KEY` (OpenAI or Anthropic)
- **GitHub Source Correlation & PRs:** Per-project GitHub Personal Access Token configured in Project Settings
- **Slack / Email Alerts:** `SLACK_WEBHOOK_URL` and/or `SMTP_HOST`
- **CI/CD Deploy Workflow:** GitHub Actions secrets `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`

---

## Database Backups & Restore

Create a timestamped, compressed backup (14-day retention by default):
```bash
PGHOST=localhost PGUSER=erris PGDATABASE=erris PGPASSWORD=... \
  BACKUP_DIR=/var/backups/erris ./scripts/backup_postgres.sh
```

Restore from a backup:
```bash
gunzip -c /var/backups/erris/erris_20261229T120000Z.sql.gz | \
  psql -h localhost -U erris -d erris
```

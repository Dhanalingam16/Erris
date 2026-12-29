# Erris — System Architecture & Phase 0 Specification

## 1. Product Overview

Erris is an Application Error Intelligence & AI-Assisted Debugging Platform built around three primary components:

1. **Erris SDK (`packages/sdk-js`)**: Lightweight, zero-dependency TypeScript SDK for Node.js, Browser, and Next.js applications.
2. **Erris Cloud (`services/api`, `services/worker`, `apps/dashboard`)**: FastAPI ingestion & query backend, Redis-backed async processing workers, PostgreSQL storage, and a Next.js developer dashboard.
3. **Erris MCP (`services/mcp`)**: Model Context Protocol server exposing authenticated, read-only diagnostic tools to AI coding assistants.

---

## 2. Repository Structure

```text
erris/
├── apps/
│   └── dashboard/          # Next.js (TypeScript, React, Tailwind CSS, Recharts)
├── packages/
│   └── sdk-js/             # Zero-dependency TypeScript SDK (Node, Browser, Next.js)
├── services/
│   ├── api/                # FastAPI HTTP API (auth, ingestion, dashboard/AI/GitHub APIs)
│   ├── worker/             # Async Redis stream consumer (grouping, persistence, alerts)
│   └── mcp/                # Standalone MCP server (read-only diagnostic tools)
├── infrastructure/
│   ├── docker/             # Service Dockerfiles
│   └── deployment/         # Production compose, TLS/reverse proxy, backup scripts
├── docs/                   # Architecture, event contracts, onboarding guides
├── tests/                  # Cross-service integration, E2E, and load tests
├── scripts/                # Local dev bootstrap, DB seed, and verification scripts
├── docker-compose.yml      # Local development infrastructure (PostgreSQL, Redis)
├── .env.example            # Environment variable template (no real secrets)
├── .gitignore
└── README.md
```

---

## 3. Service Boundaries

| Component | Responsibilities | Explicitly Out of Scope |
| :--- | :--- | :--- |
| **`packages/sdk-js`** | Exception/rejection capture, fixed-size ring-buffer breadcrumbs (max 30), recursive PII scrubbing, bounded batching & queuing, async HTTP transport with jittered retries, graceful flush/shutdown. | Synchronous network I/O, heavy CPU work on host thread, Node-only imports in browser bundles. |
| **`services/api`** | User & org auth, API key lifecycle, `POST /api/v1/events` validation/rate-limiting/enqueue, REST endpoints for dashboard, AI debugging orchestration, GitHub integration, alert config. | Synchronous error grouping or heavy stack-frame normalization on the ingestion request path. |
| **`services/worker`** | Consumes `erris:ingest:events` Redis stream, normalizes payloads, computes deterministic fingerprints, upserts `issues`, inserts `events`, evaluates alert rules, routes failures to `erris:ingest:dlq`. | Serving external HTTP traffic. |
| **`services/mcp`** | Exposes read-only MCP tools (`list_projects`, `get_recent_errors`, `get_issue_details`, `get_error_timeline`, `get_release_information`, `search_issues`) with strict org/project scoping. | Mutating application state or bypassing org isolation. |
| **`apps/dashboard`** | Developer UI (auth, onboarding, issues, stack traces, timelines, releases, settings, API keys, team management). | Direct PostgreSQL/Redis connections (all data flows through `services/api`). |

---

## 4. SDK Event Schema (`v1.0`)

Every event emitted by `@erris/sdk` conforms to the `ErrisEventV1` contract:

```json
{
  "schema_version": "1.0",
  "event_id": "550e8400-e29b-41d4-a716-446655440000",
  "timestamp": "2026-12-29T09:30:00.000Z",
  "level": "error",
  "platform": "node",
  "environment": "production",
  "release": "1.4.2+abc1234",
  "exception": {
    "type": "TypeError",
    "value": "Cannot read properties of undefined (reading 'id')",
    "mechanism": {
      "type": "onerror",
      "handled": false
    },
    "stacktrace": {
      "frames": [
        {
          "filename": "src/services/checkout.ts",
          "function": "createOrder",
          "lineno": 42,
          "colno": 18,
          "in_app": true
        }
      ]
    }
  },
  "request": {
    "method": "POST",
    "url": "https://api.example.com/v1/orders",
    "route": "/v1/orders",
    "headers": {
      "authorization": "[REDACTED]",
      "user-agent": "Mozilla/5.0"
    }
  },
  "breadcrumbs": [
    {
      "timestamp": "2026-12-29T09:29:58.120Z",
      "category": "http",
      "type": "http",
      "level": "info",
      "message": "POST /v1/payments -> 502",
      "data": { "status_code": 502, "duration_ms": 310 }
    }
  ],
  "contexts": {
    "runtime": { "name": "node", "version": "25.8.1" },
    "os": { "name": "linux", "version": "6.8" }
  },
  "tags": {
    "service": "checkout-api"
  },
  "extra": {},
  "sdk": {
    "name": "@erris/sdk",
    "version": "0.1.0"
  }
}
```

### Schema & Queue Bounds
- **Breadcrumbs**: Fixed-size ring buffer, max `30` entries.
- **PII Scrubbing**: Applied recursively *before* queue insertion (denylist keys, email, Bearer, JWT, credit card candidates, `WeakSet` circular protection, max depth `8`).
- **Batching**: Max `20` events per batch, flush interval `5000 ms`, max queue `100` events, bounded queue bytes, drop-oldest backpressure policy with dropped count tracking.

---

## 5. SDK-to-Backend Communication Contract

### Ingestion Endpoint
- **Method & Path**: `POST /api/v1/events`
- **Authentication**: `X-Erris-Key: <project_api_key>` (or `Authorization: Bearer <project_api_key>`)
- **Headers**:
  - `Content-Type: application/json`
  - `X-Erris-SDK: @erris/sdk/<version>`

### Request Envelope
```json
{
  "sent_at": "2026-12-29T09:30:01.000Z",
  "sdk": { "name": "@erris/sdk", "version": "0.1.0" },
  "events": [ /* 1..20 ErrisEventV1 objects */ ]
}
```

### Size & Rate Limits
- Max single serialized event: `64 KB`
- Max batch request payload: `512 KB`
- Per-project rate limit enforced in Redis (sliding window / token bucket).

### Response Semantics & Retry Contract
| HTTP Status | Meaning | SDK Action |
| :--- | :--- | :--- |
| `202 Accepted` | Batch validated and queued to Redis (`{ accepted, rejected, batch_id }`) | Clear batch |
| `400 Bad Request` | Malformed JSON or schema validation error | Drop batch (do not retry) |
| `401 Unauthorized` / `403 Forbidden` | Invalid, missing, or revoked API key | Drop batch (do not retry) |
| `413 Payload Too Large` | Request exceeds 512 KB | Drop batch (do not retry) |
| `429 Too Many Requests` | Rate limit exceeded (`Retry-After` header) | Retry with `Retry-After` / backoff (max 3 attempts) |
| `5xx` / Network Error | Transient backend or transport failure | Retry with exponential backoff + jitter (max 3 attempts) |

---

## 6. Initial Database Entities (PostgreSQL)

All tenant-scoped tables enforce **organization-level data isolation** (`organization_id` foreign key + query scoping).

1. **`users`**: `id` (UUID PK), `email` (unique), `password_hash`, `full_name`, `is_active`, `created_at`, `updated_at`.
2. **`organizations`**: `id` (UUID PK), `name`, `slug` (unique), `created_at`, `updated_at`.
3. **`organization_members`**: `id` (UUID PK), `organization_id` (FK), `user_id` (FK), `role` (`owner | admin | member`), `created_at`. Unique `(organization_id, user_id)`.
4. **`projects`**: `id` (UUID PK), `organization_id` (FK), `name`, `slug`, `platform`, `created_at`, `updated_at`. Unique `(organization_id, slug)`.
5. **`api_keys`**: `id` (UUID PK), `project_id` (FK), `name`, `key_prefix`, `key_hash` (unique, SHA-256), `scopes` (JSONB), `last_used_at`, `revoked_at`, `created_by` (FK), `created_at`.
6. **`releases`**: `id` (UUID PK), `project_id` (FK), `version`, `commit_sha`, `repository`, `deployed_at`, `created_at`. Unique `(project_id, version)`.
7. **`issues`**: `id` (UUID PK), `organization_id` (FK), `project_id` (FK), `fingerprint`, `title`, `culprit`, `level`, `status` (`unresolved | resolved | ignored`), `event_count`, `first_seen`, `last_seen`, `first_release_id` (FK), `last_release_id` (FK), `assigned_to` (FK nullable), `created_at`, `updated_at`. Unique `(project_id, fingerprint)`.
8. **`events`**: `id` (UUID PK), `organization_id` (FK), `project_id` (FK), `issue_id` (FK), `release_id` (FK nullable), `event_id` (UUID), `timestamp`, `environment`, `route`, `exception_type`, `exception_value`, `stacktrace` (JSONB), `breadcrumbs` (JSONB), `contexts` (JSONB), `request` (JSONB), `tags` (JSONB), `extra` (JSONB), `created_at`. Unique `(project_id, event_id)`.
9. **`issue_activity`**: `id` (UUID PK), `issue_id` (FK), `actor_user_id` (FK nullable), `action`, `metadata` (JSONB), `created_at`.
10. **`alerts`**: `id` (UUID PK), `project_id` (FK), `name`, `rule_type` (`new_issue | spike | regression`), `threshold_config` (JSONB), `channels` (JSONB), `is_enabled`, `last_triggered_at`, `created_at`.
11. **`integrations`**: `id` (UUID PK), `organization_id` (FK), `project_id` (FK nullable), `provider` (`github | slack | llm`), `config` (JSONB), `encrypted_credentials`, `is_active`, `created_at`, `updated_at`.
12. **`audit_logs`**: `id` (UUID PK), `organization_id` (FK), `actor_user_id` (FK nullable), `action`, `resource_type`, `resource_id`, `ip_address`, `metadata` (JSONB), `created_at`.

### Issue vs. Event Separation
- **`issues`** stores the grouped problem state (fingerprint, status, occurrence count, first/last seen, assigned user).
- **`events`** stores individual occurrences referencing `issue_id`, allowing thousands of occurrences per issue without duplicating issue metadata.

---

## 7. Key Architectural Decisions (Phase 0)

1. **Monorepo without premature microservices**: Single repo with clear boundaries (`sdk-js`, `api`, `worker`, `mcp`, `dashboard`). Local development runs PostgreSQL and Redis in Docker Compose while services can run natively or in containers.
2. **Async-first ingestion**: `POST /api/v1/events` only authenticates, validates, rate-limits, and enqueues to Redis Streams (`erris:ingest:events`), returning `202 Accepted`. Heavy fingerprinting and DB writes happen in `services/worker`.
3. **Hashed API keys**: Raw project API keys are shown once at creation and stored as SHA-256 hashes (`key_hash`) with a short non-secret `key_prefix` for lookup/display.
4. **Zero-dependency SDK**: `packages/sdk-js` uses standard Web/Node `fetch` and `crypto.randomUUID` (with safe fallback) to eliminate supply-chain and bundle-size bloat.

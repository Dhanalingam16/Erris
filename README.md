# Erris

**Application Error Intelligence & AI-Assisted Debugging Platform**

Erris enables developers to capture runtime exceptions from Node.js, Browser, and Next.js applications, process and group errors asynchronously, inspect diagnostics in a web dashboard, and investigate root causes via an authenticated Model Context Protocol (MCP) server and AI debugging engine.

## Architecture

See [docs/architecture.md](docs/architecture.md) for the full Phase 0 specification, service boundaries, SDK event schema, ingestion contract, and database model.

## Local Infrastructure

1. Copy `.env.example` to `.env` and update secrets.
2. Start PostgreSQL and Redis:
   ```bash
   docker compose up -d
   ```
3. Verify health:
   ```bash
   docker compose ps
   ```

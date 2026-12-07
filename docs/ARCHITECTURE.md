# Architecture decision record

## Target topology

- Public marketing site and customer web application: Next.js + TypeScript.
- API/business layer: FastAPI.
- Domain: framework-independent Python package.
- Persistence: PostgreSQL + SQLAlchemy + Alembic.
- File storage: private EU-region object storage, short-lived signed downloads.
- Background processing: separate queue/workers for parsing and matching.
- Observability: structured logs, metrics, tracing/error reporting and append-only audit events.

## Tenancy model

Users and companies are distinct. Model company membership explicitly (`tenant_memberships`) with roles. Every customer-owned row carries `tenant_id`. Resolve tenant context from authenticated membership, never from a browser-supplied tenant id alone. Test cross-tenant access for every endpoint, object, export and background job. Consider PostgreSQL row-level security as defence in depth.

## Domain boundaries

- `ingestion`: upload screening, file hashes, immutable original.
- `parsers`: syntax-specific document extraction; no business decisions.
- `normalization`: canonical invoice, PO, receipt and unit/currency models.
- `reconciliation`: deterministic calculations and traceable allocations.
- `exceptions`: status transitions, evidence and resolution notes.
- `rules`: draft, independent approval, version, expiry, revoke and audit.
- `persistence`: tenant-scoped repositories and migrations.
- `api`: identity, authorization, idempotency, throttling and contracts.
- `web`: dashboard, invoice workbench, exception queue, supplier/rule administration.

## Financial invariants

Use `Decimal` and explicit currency precision. Never use binary float for payable values. Every allocation references source invoice, PO and receipt lines. Ambiguity is review-only. Persist the algorithm and policy version used for each result. A match is not payment approval.

## Current delivery status

This repository includes domain contracts, reconciliation and governed-rule prototypes with unit tests. It does not include API, database, auth, tenant-scoped repositories, file storage, frontend or deployment.

# Roadmap and quality gates

## Phase 0 — Domain correctness (included)
- [x] Strict canonical domain contracts
- [x] Decimal-only money input and rounding
- [x] Deterministic line-level matching slice
- [x] Multiple goods receipt aggregation
- [x] Conservative exception handling
- [x] Draft/independent approval/expiry/revocation rule lifecycle
- [ ] Cumulative allocations across multiple invoices per PO line
- [ ] One invoice across multiple PO lines with manual allocation editor
- [ ] Credit-note allocation and sign conventions
- [ ] Property-based, mutation and fuzz testing

## Phase 1 — Ingestion
- [ ] Audit existing Rechnungsklar parser against official and adversarial UBL/CII/XRechnung/ZUGFeRD fixtures
- [ ] Parse references, tax subtotals, allowances/charges, payment terms and document type
- [ ] Versioned KoSIT validation adapter and preserved report
- [ ] PDF/XML cross-check requiring human confirmation
- [ ] Safe upload screening, malware quarantine and isolated parsing workers

## Phase 2 — Platform foundation
- [ ] PostgreSQL schema, migrations and tenant memberships
- [ ] RBAC, authentication, MFA and object-level authorization
- [ ] Tenant-scoped repositories and PostgreSQL RLS defence in depth
- [ ] Append-only audit events and rule version history
- [ ] FastAPI API, idempotent jobs and background queue

## Phase 3 — Customer web application
- [ ] Next.js/TypeScript interface, German and English
- [ ] Company onboarding, invitation, user/role administration
- [ ] Invoice inbox and document workbench
- [ ] Exception resolution and rule approval workbench
- [ ] Supplier profiles, exports, deletion and billing

## Phase 4 — Controlled pilot
- [ ] Synthetic fixtures covering edge cases
- [ ] Customer discovery and workflow shadowing
- [ ] ERP-neutral CSV import/export before expensive direct ERP connectors
- [ ] Security review, runbooks, service monitoring and support process
- [ ] Baseline and measured success criteria before any automation claims

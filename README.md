# Invoice Intelligence — Upgrade Foundation

This is the first engineering tranche for the unified product direction derived from **Rechnungsklar** and **Autonoma**.

**Status: domain foundation / prototype. It is not production-ready.** It does not yet include a web UI, authentication, PostgreSQL persistence, secure file storage, ERP adapters, a statutory archive, tax advice, or payment execution.

## What is included

- Strict Pydantic v2 domain models for invoices, purchase orders, PO lines and goods receipts.
- Decimal-only money and quantity handling; binary float inputs are rejected.
- Conservative, deterministic line-level 3-way reconciliation.
- Aggregation of multiple goods receipts for one PO line.
- Explicit exceptions for unknown/ambiguous lines, missing PO evidence, mismatched supplier/currency, price variance, excess quantity and insufficient receipt evidence.
- A governed rule lifecycle: draft → approved by a different user → revoked/expired. Rules are tenant-scoped and time-bounded.
- High-risk cases cannot be silently cleared by rules. Duplicate and bank-account exceptions are intentionally not auto-resolvable.
- Unit tests for financial arithmetic, matching, partial receipts, cross-tenant inputs and rule governance.
- Detailed source-code audit and architecture/security roadmap.

## Quick start

Python 3.11 or newer is required.

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
pytest
ruff check .
```

## Relationship to the existing repositories

Keep both original Streamlit repositories intact as portfolio demos. This repository is a clean engineering foundation, not a destructive merge. Migrate selected document-parser code from Rechnungsklar only after adding official fixtures and security/resource-limit tests. Rebuild Autonoma's rule engine semantics instead of copying its current rule application logic.

## Important constraints

- No fuzzy match automatically approves an invoice.
- A missing goods receipt is missing evidence, not proof of non-delivery.
- The current slice supports one invoice line to one PO line per evaluation. It does **not** yet track cumulative allocations across several invoices against the same PO line.
- Credit notes always require review in this first slice.
- Every result is deterministic, but a production deployment still needs versioned configuration, persistence, audit events and independent security testing.

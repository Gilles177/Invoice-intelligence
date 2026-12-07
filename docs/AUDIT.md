# Source-code audit — 7 December 2026

Repositories inspected:
- https://github.com/Gilles177/rechnungsklar
- https://github.com/Gilles177/autonoma

This is a static source review of the public default branches. I did not clone or execute the original Streamlit applications, inspect their hosted deployments, run a dependency scanner, or test real invoices. Findings below are based on visible source and repository contents; they are not a penetration test or a formal code certification.

## Executive recommendation

**Do not merge the two existing Streamlit apps directly and do not expose their current capabilities as a paid multi-tenant SaaS.** Preserve them as portfolio demos. Start a clean platform repository with a framework-independent Python domain core, then migrate selected parser/reporting components only after targeted tests.

Rechnungsklar is the stronger document-ingestion prototype. Autonoma is the stronger workflow/exception demonstration. Neither currently constitutes a production backend.

## Repository inventory

### Rechnungsklar

Visible files: `app.py` (~81 KB), `rechnungsklar/models.py`, `parser.py`, `validation.py`, `exports.py`, `requirements.txt`, assets and README. No visible automated test suite, CI workflow, migration layer, database, authentication or backend service.

The README accurately describes a portfolio demo: public demo mode, upload disabled, synthetic examples, session-only review state, no company workspaces, no persistent documents, and local preflight checks that are not full EN 16931 validation.

### Autonoma

Visible files: `app/autonoma.py`, `src/core`, `src/ingestion/generator.py`, `src/rules/{engine,loop,models,store}.py`, `src/reports`, i18n and UI theme. No visible automated test suite, CI workflow, database, authentication or API. A tracked `data/rules.json` seeds rule state.

README labels the app “AI-native” and “autonomous”, but the inspected application code is a deterministic synthetic-data simulation with rule choices; its requirements do not show an LLM/ML runtime or ERP/payment integration. The live demo should be marketed accordingly.

## Findings by priority

### P0 — Do not use current Autonoma rule engine for real financial workflows

1. `src/rules/loop.py`: `DUPLICATE_WHITELIST` matches every duplicate exception for the supplier. One legitimate split invoice can therefore suppress unrelated future duplicates for that supplier.
2. `app/autonoma.py`: “Accept invoice amount” and “Use PO amount” both create `PRICE_TOLERANCE` rules with the same PO target and empty payload. The choice is not encoded; both paths match the same class of exception.
3. `app/autonoma.py` + `src/rules/loop.py`: “Reject — keep master IBAN” creates an `INVOICE_RELEASED` rule. That rule matches any exception with the invoice ID, not specifically the IBAN exception. It can therefore suppress unrelated exceptions on that invoice. The copy also says duplicate invoices are “blocked from payment”, but no payment/blocking integration exists in the inspected code.
4. `IBAN_APPROVAL` can automatically resolve future IBAN-change exceptions for the same supplier/account value without a second-person verification workflow, evidence, validity period, or external master-data update. Bank-account changes should remain manual/high-risk until a controlled verification workflow exists.
5. Rules have no tenant, creator/approver separation, approval state, expiry, version or revocation metadata. A user's answer becomes an active rule immediately.

### P0 — Shared persistence risk in the Autonoma demo

`app/autonoma.py` creates a `RuleStore` using the relative path `data/rules.json`; the store loads and saves that file. The file is tracked in the repository. Streamlit sessions are not isolated by that file. In a shared deployment, a user decision can affect persisted state loaded by later sessions. This is demo-state contamination, not a production multi-tenant design.

`src/rules/store.py` silently replaces all in-memory rules with an empty list if JSON loading or model validation fails. That hides corruption/schema problems. `save()` writes directly rather than atomically and has no locking or concurrency protection.

### P1 — Financial model and matching defects

1. `src/core/models.py` uses `float` for invoice/PO/receipt amounts and VAT rates. Financial arithmetic should use `Decimal` end-to-end.
2. `src/rules/engine.py` compares whole-invoice net total to whole-PO net total. It does not reconcile invoice lines, ordered quantities, received quantities, partial deliveries, multiple invoices, multiple POs or line-level allowances.
3. `detect_missing_grn` checks whether a PO has any receipt at all, not whether its quantities have been received. A partial GRN can hide a shortfall; the rule cannot distinguish full and partial receipt evidence.
4. Duplicate heuristics compare amounts and dates and can only be candidate signals. They should never be treated as proof or auto-blocked without human review and stronger identifiers.
5. Tax expectations in `src/core/constants.py` are simplified category-to-one-rate assumptions. Real invoices require context-aware validation; this heuristic must not be used as tax correctness advice.

### P1 — Document parser and upload pipeline need additional controls

Positive: Rechnungsklar uses `defusedxml` for XML parsing and `Decimal` for extracted monetary amounts. Its public demo mode explicitly disables uploads.

Required improvements before real uploads:
- Put parser-level size limits around raw XML and decompressed embedded files, not only UI upload size.
- Add PDF page-count, attachment-size, time and memory limits; isolate PDF processing from API workers.
- Validate actual file signature/content, not just file extension.
- Sanitize ZIP entry names in `rechnungsklar/exports.py`; the original upload filename is written as an archive member. A hostile filename can become a path traversal hazard when a user extracts the ZIP.
- Add malformed/large XML, encrypted PDF, oversized embedded stream, multiple attachments, duplicate fields and parser-timeout fixtures.
- CII date parsing should interpret the actual date format code. Current `_date` mostly reformats 8-digit values and otherwise returns raw text.
- CII line-price extraction prioritizes gross price before net price; confirm business semantics against representative EN 16931/CII samples.
- Credit-note quantities/signs and document-specific totals need explicit handling and tests.
- `pdf_review_hints` only looks for EUR markers when comparing totals; currency-aware handling is needed.

### P1 — Product and operations gaps

- Neither repository has user authentication, organization membership, RBAC, database persistence, API, tenant isolation, object storage, background processing, operational monitoring or billing.
- A Streamlit session or JSON file is not a suitable multi-user backend.
- No visible automated test suite or CI checks were found in either repository tree.
- Dependency constraints are minimal; reproducible lockfiles and automated vulnerability/dependency checks are needed.
- Autonoma README advertises MIT but the visible repository does not contain a `LICENSE` file and GitHub repository metadata reports no detected licence. Rechnungsklar explicitly says it has no open-source licence. Clarify licensing before third-party contributions or redistribution.

## Reuse decisions

| Component | Decision | Reason |
|---|---|---|
| Rechnungsklar `parser.py` | Reuse after hardening | Security-conscious XML baseline and existing UBL/CII/ZUGFeRD work; parser fixtures/limits missing |
| Rechnungsklar `models.py` | Adapt | `Decimal` is useful, but strings/dates and persistence-oriented domain boundaries need normalization |
| Rechnungsklar `validation.py` | Split | Local preflight and KoSIT adapter should be separate from deterministic business reconciliation |
| Rechnungsklar `exports.py` | Reuse selectively | CSV formula protection is helpful; ZIP path sanitization and audit semantics need improvement |
| Rechnungsklar `app.py` | Keep demo only | Large UI/application file; session state and presentation tightly coupled |
| Autonoma `engine.py` | Rebuild | Aggregate float comparisons are not adequate for 2-/3-way line-level reconciliation |
| Autonoma `loop.py` | Rebuild | Overbroad and semantically incorrect rules can clear unrelated exceptions |
| Autonoma `store.py` | Replace | JSON file persistence, silent data loss on parse error, no locking/tenant isolation |
| Autonoma `generator.py` | Reuse only as synthetic fixture source | Deterministic fixtures are useful, but generated IDs/IBANs/tax values are not real-world validated |
| Autonoma reports and i18n | Reuse after review | Useful presentation content, but not part of the financial domain core |
| Autonoma UI theme | Optional visual reference | Can inform design system; avoid migrating UI logic into backend |

## Architecture decision

Create a new repository with these boundaries:

- `domain`: validated contracts, money, reconciliation and rule governance.
- `ingestion`: safe upload, hashing and file-type validation.
- `parsers`: UBL, CII, ZUGFeRD and later CSV/Excel adapters.
- `application`: workflows, audit and permissions.
- `api`: FastAPI endpoints.
- `persistence`: PostgreSQL repositories and migrations.
- `workers`: sandboxed parsing/matching jobs.
- `web`: Next.js/TypeScript marketing site and customer application.

The included implementation covers only the first `domain` slice. It intentionally does not claim that authentication, tenant-scoped persistence or production file handling exists yet.


## Source files reviewed

- [Rechnungsklar app.py](https://github.com/Gilles177/rechnungsklar/blob/main/app.py)
- [Rechnungsklar parser.py](https://github.com/Gilles177/rechnungsklar/blob/main/rechnungsklar/parser.py)
- [Rechnungsklar validation.py](https://github.com/Gilles177/rechnungsklar/blob/main/rechnungsklar/validation.py)
- [Rechnungsklar exports.py](https://github.com/Gilles177/rechnungsklar/blob/main/rechnungsklar/exports.py)
- [Autonoma app.py](https://github.com/Gilles177/autonoma/blob/main/app/autonoma.py)
- [Autonoma exception engine](https://github.com/Gilles177/autonoma/blob/main/src/rules/engine.py)
- [Autonoma rule application](https://github.com/Gilles177/autonoma/blob/main/src/rules/loop.py)
- [Autonoma rule store](https://github.com/Gilles177/autonoma/blob/main/src/rules/store.py)
- [Autonoma rule model](https://github.com/Gilles177/autonoma/blob/main/src/rules/models.py)
- [Autonoma persisted demo rules](https://github.com/Gilles177/autonoma/blob/main/data/rules.json)

## Execution and publication status

The original Streamlit applications were statically reviewed but not executed in this environment. The new domain package's own tests were run locally. GitHub accepted repository reads but rejected branch creation and file/blob writes with HTTP 403 (`Resource not accessible by integration`); therefore no commit or pull request was created and neither original `main` branch was modified.

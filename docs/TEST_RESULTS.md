# Test results — first engineering tranche

Run date: 7 December 2026

## Local verification

- Python: 3.13.5
- Pydantic: 2.13.5
- Pytest: 9.0.2
- Result: **42 passed**
- Line coverage: **92%** across `invoice_intelligence`
- `python -m compileall`: passed
- Editable package installation without build isolation: passed
- CLI example (`python -m invoice_intelligence`): passed

## Not yet verified

- Python 3.11 and 3.12: a CI matrix is configured but those jobs have not run here.
- Ruff lint: the Ruff executable was not installed in the local offline environment. The GitHub Actions workflow runs `ruff check .` when pushed.
- Original Rechnungsklar and Autonoma Streamlit apps: source-reviewed, not executed.
- Official invoice conformance, external KoSIT service, malware scanning, PDF sandboxing, database, authentication, multi-tenant HTTP authorization, cloud deployment, performance and penetration testing: not part of this tranche.

Coverage is a test signal, not proof of correctness or production readiness.

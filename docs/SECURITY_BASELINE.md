# Security baseline — release gates, not a certification

Before accepting real customer invoices:

- Authentication, account recovery, secure sessions and MFA for privileged roles.
- Tenant membership and object-level authorization on each endpoint, query, export, storage key and worker task.
- Cross-tenant isolation tests including guessed IDs and asynchronous/background tasks.
- Private encrypted object storage and short-lived signed download links.
- File allow-list, magic-byte validation, size/page/decompression limits, parser timeouts and malware quarantine.
- Hardened XML parsing with network access disabled; isolated PDF parsing workers with CPU/memory constraints.
- Rate limiting, secure headers, CSRF/CORS controls and managed secrets.
- Immutable originals, hashes, access logs and append-only audit events.
- Tested backups/restores, deletion workflow, retention schedule and incident response plan.
- GDPR controller/processor assessment, DPA/AVV, subprocessor list, international transfer assessment and TOMs based on actual deployment.
- Independent threat model and penetration test before processing sensitive real invoices at scale.

Never log complete invoices, bank details or secrets. Never expose public document URLs. Never trust a tenant id supplied by the browser. Never auto-approve from fuzzy matching or LLM output. Never market CSV/ZIP exports as a certified legal archive.

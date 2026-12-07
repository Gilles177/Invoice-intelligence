# Product specification — v0.1

## Initial customer hypothesis

Technical wholesalers/distributors in Germany may have recurring invoice volumes and purchasing/receiving workflows that produce meaningful mismatch work. This is an unvalidated segment hypothesis. Interview buyers and operators before treating market size, willingness-to-pay or competitor differentiation as established.

## Job to be done

Help finance/AP teams determine whether billed products, quantities, units, prices and receipt evidence align with purchasing records, and explain discrepancies without silently taking accounting/payment decisions.

## MVP scope

- Structured invoice intake: XRechnung/UBL, CII and ZUGFeRD.
- Immutable original file, cryptographic hash and processing evidence.
- Invoice-to-PO and invoice-to-goods-receipt matching at line level.
- Partial receipt aggregation and explainable exceptions.
- Human review and independently approved, tenant-scoped rules.
- Review exports (not a statutory archive).

## Explicit non-goals

No payment execution, autonomous payment approval, ERP replacement, general ledger, tax advice, guaranteed tax correctness, GoBD certification, or uncontrolled LLM decisions.

## Pilot metrics

- Exception precision / false-positive rate per rule.
- Median exception handling time.
- Validated straight-through match rate (only after the customer approves the acceptance criteria).
- Manual overrides and rule revocations.
- Customer onboarding and integration time.
- Measured minutes saved against a documented baseline.

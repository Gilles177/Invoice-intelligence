from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from invoice_intelligence.domain.models import (
    Currency, DocumentKind, ExceptionCode, GoodsReceipt, GoodsReceiptLine, MatchingPolicy,
    Invoice, InvoiceLine, MatchStatus, PurchaseOrder, PurchaseOrderLine,
    ReconciliationException, Severity,
)
from invoice_intelligence.domain.reconcile import reconcile_invoice
from invoice_intelligence.domain.rules import (
    BusinessRule, RuleKind, RuleStatus, approve_rule, apply_approved_rules, revoke_rule,
)


def graph(inv_qty="80", receipts=("80",), po_qty="100", inv_price="10.00", po_price="10.00"):
    tenant = uuid4()
    po_line = PurchaseOrderLine(
        line_number="10", item_code="SKU-1", description="Steel fasteners",
        ordered_quantity=po_qty, unit="EA", unit_price=po_price,
        net_amount=str(Decimal(po_qty) * Decimal(po_price)),
    )
    po = PurchaseOrder(
        tenant_id=tenant, supplier_id="SUP-1", po_number="PO-1",
        currency=Currency.EUR, issued_on=date(2026, 1, 1), lines=(po_line,),
    )
    goods_receipts = tuple(
        GoodsReceipt(
            tenant_id=tenant, supplier_id="SUP-1", po_number="PO-1",
            received_on=date(2026, 1, index + 2),
            lines=(GoodsReceiptLine(purchase_order_line_id=po_line.id, received_quantity=qty),),
        ) for index, qty in enumerate(receipts)
    )
    invoice_line = InvoiceLine(
        line_number="10", supplier_item_code="SKU-1", description="Fasteners",
        quantity=inv_qty, unit="EA", unit_price=inv_price,
        net_amount=str(Decimal(inv_qty) * Decimal(inv_price)),
    )
    invoice = Invoice(
        tenant_id=tenant, supplier_id="SUP-1", invoice_number="INV-1",
        issue_date=date(2026, 1, 5), currency=Currency.EUR,
        purchase_order_references=("PO-1",), net_amount=invoice_line.net_amount,
        tax_amount="0", gross_amount=invoice_line.net_amount, lines=(invoice_line,),
    )
    return invoice, po, goods_receipts


def test_exact_three_way_match_with_multiple_receipts():
    invoice, po, receipts = graph(inv_qty="80", receipts=("40", "40"))
    result = reconcile_invoice(invoice, (po,), receipts)
    assert result.status == MatchStatus.MATCHED
    assert result.allocations[0].receipt_evidenced_quantity == Decimal("80")
    assert len(result.allocations[0].receipt_line_ids) == 2


def test_partial_delivery_evidence_shortfall_requires_review():
    invoice, po, receipts = graph(inv_qty="100", receipts=("40", "40"))
    result = reconcile_invoice(invoice, (po,), receipts)
    assert result.status == MatchStatus.REVIEW
    assert any(x.code == ExceptionCode.MISSING_RECEIPT_EVIDENCE for x in result.exceptions)
    assert result.allocations[0].receipt_evidenced_quantity == Decimal("80")


def test_invoice_quantity_over_po_requires_review():
    invoice, po, receipts = graph(inv_qty="110", receipts=("110",), po_qty="100")
    result = reconcile_invoice(invoice, (po,), receipts)
    assert result.status == MatchStatus.REVIEW
    assert any(x.code == ExceptionCode.QUANTITY_OVER_ORDER for x in result.exceptions)


def test_price_variance_uses_line_amount():
    invoice, po, receipts = graph(inv_qty="10", receipts=("10",), inv_price="12", po_price="10")
    result = reconcile_invoice(invoice, (po,), receipts)
    assert result.status == MatchStatus.REVIEW
    assert any(x.code == ExceptionCode.PRICE_VARIANCE for x in result.exceptions)


def test_unmapped_line_is_review_not_auto_approved():
    invoice, po, receipts = graph()
    line = invoice.lines[0].model_copy(update={"line_number": "999", "supplier_item_code": "NOPE"})
    changed = invoice.model_copy(update={"lines": (line,)})
    result = reconcile_invoice(changed, (po,), receipts)
    assert result.status == MatchStatus.REVIEW
    assert not result.allocations
    assert any(x.code == ExceptionCode.UNKNOWN_ITEM for x in result.exceptions)


def test_duplicate_line_candidates_are_ambiguous():
    invoice, po, receipts = graph()
    other_line = PurchaseOrderLine(
        line_number="10", item_code="SKU-OTHER", ordered_quantity="100", unit="EA",
        unit_price="10", net_amount="1000",
    )
    other_po = PurchaseOrder(
        tenant_id=invoice.tenant_id, supplier_id="SUP-1", po_number="PO-2",
        currency=Currency.EUR, issued_on=date(2026, 1, 1), lines=(other_line,),
    )
    invoice = invoice.model_copy(update={"purchase_order_references": ("PO-1", "PO-2")})
    result = reconcile_invoice(invoice, (po, other_po), receipts)
    assert result.status == MatchStatus.REVIEW
    assert any(x.code == ExceptionCode.AMBIGUOUS_MATCH for x in result.exceptions)


def test_duplicate_invoice_lines_aggregate_before_quantity_check():
    invoice, po, receipts = graph(inv_qty="60", receipts=("100",), po_qty="100")
    original = invoice.lines[0]
    second = original.model_copy(update={
        "id": uuid4(), "line_number": "10", "quantity": Decimal("60"),
        "net_amount": Decimal("600.00"),
    })
    invoice = invoice.model_copy(update={
        "lines": (original, second), "net_amount": Decimal("1200.00"),
        "gross_amount": Decimal("1200.00"),
    })
    result = reconcile_invoice(invoice, (po,), receipts)
    assert result.status == MatchStatus.REVIEW
    assert any(x.code == ExceptionCode.QUANTITY_OVER_ORDER for x in result.exceptions)
    assert all(x.cumulative_invoice_quantity == Decimal("120") for x in result.allocations)


def test_cross_tenant_records_are_rejected():
    invoice, po, receipts = graph()
    foreign_po = po.model_copy(update={"tenant_id": uuid4()})
    with pytest.raises(ValueError, match="Cross-tenant"):
        reconcile_invoice(invoice, (foreign_po,), receipts)


def test_supplier_mismatch_is_critical_and_review():
    invoice, po, receipts = graph()
    wrong_po = po.model_copy(update={"supplier_id": "SUP-OTHER"})
    result = reconcile_invoice(invoice, (wrong_po,), receipts)
    assert result.status == MatchStatus.REVIEW
    assert any(x.severity == Severity.CRITICAL for x in result.exceptions)


def test_credit_note_requires_review_in_first_release():
    invoice, po, receipts = graph()
    credit = invoice.model_copy(update={"kind": DocumentKind.CREDIT_NOTE})
    result = reconcile_invoice(credit, (po,), receipts)
    assert result.status == MatchStatus.REVIEW
    assert result.exceptions[0].code == ExceptionCode.CREDIT_NOTE_REVIEW


def test_float_money_input_is_rejected_by_pydantic():
    with pytest.raises((TypeError, ValidationError)):
        InvoiceLine(quantity="1", unit="EA", unit_price=0.1, net_amount="0.10")


def test_inconsistent_invoice_totals_are_rejected():
    with pytest.raises(ValidationError):
        Invoice(tenant_id=uuid4(), supplier_id="S", invoice_number="I",
                issue_date=date(2026, 1, 1), currency=Currency.EUR,
                net_amount="10", tax_amount="1.90", gross_amount="12",
                lines=(InvoiceLine(quantity="1", unit="EA", unit_price="10", net_amount="10"),))


def test_approved_rule_requires_independent_approver():
    creator, approver = uuid4(), uuid4()
    draft = BusinessRule(tenant_id=uuid4(), kind=RuleKind.SUPPLIER_PO_EXEMPTION,
                         target_id="SUP-1", rationale="Recurring subscription", created_by=creator,
                         expires_at=datetime.now(timezone.utc) + timedelta(days=30))
    with pytest.raises(ValueError, match="different user"):
        approve_rule(draft, creator)
    approved = approve_rule(draft, approver)
    assert approved.status == RuleStatus.APPROVED
    assert approved.approved_by == approver


def test_draft_rule_never_auto_resolves_exception():
    invoice, _, _ = graph()
    ex = ReconciliationException(tenant_id=invoice.tenant_id, invoice_id=invoice.id,
        code=ExceptionCode.MISSING_PO, severity=Severity.WARNING,
        message="No PO", rule_key="po.missing", supplier_id="SUP-1")
    draft = BusinessRule(tenant_id=invoice.tenant_id, kind=RuleKind.SUPPLIER_PO_EXEMPTION,
        target_id="SUP-1", rationale="Approved vendor", created_by=uuid4(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=30))
    remaining, resolved = apply_approved_rules((ex,), (draft,))
    assert remaining == (ex,)
    assert resolved == ()


def test_approved_supplier_rule_is_tenant_scoped():
    invoice, _, _ = graph()
    ex = ReconciliationException(tenant_id=invoice.tenant_id, invoice_id=invoice.id,
        code=ExceptionCode.MISSING_PO, severity=Severity.WARNING,
        message="No PO", rule_key="po.missing", supplier_id="SUP-1")
    draft = BusinessRule(tenant_id=invoice.tenant_id, kind=RuleKind.SUPPLIER_PO_EXEMPTION,
        target_id="SUP-1", rationale="Recurring subscription", created_by=uuid4(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=30))
    approved = approve_rule(draft, uuid4())
    other_tenant = approved.model_copy(update={"tenant_id": uuid4()})
    remaining, resolved = apply_approved_rules((ex,), (other_tenant,))
    assert remaining == (ex,)
    assert not resolved


def test_one_time_rule_targets_only_one_exception():
    invoice, _, _ = graph()
    ex1 = ReconciliationException(tenant_id=invoice.tenant_id, invoice_id=invoice.id,
        code=ExceptionCode.MISSING_PO, severity=Severity.WARNING,
        message="No PO", rule_key="po.missing", supplier_id="SUP-1")
    ex2 = ex1.model_copy(update={"id": uuid4()})
    draft = BusinessRule(tenant_id=invoice.tenant_id, kind=RuleKind.ONE_TIME_EXCEPTION_RESOLUTION,
        target_id=str(ex1.id), source_exception_id=ex1.id,
        rationale="One-time reviewed exception", created_by=uuid4(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=1))
    approved = approve_rule(draft, uuid4())
    remaining, resolved = apply_approved_rules((ex1, ex2), (approved,))
    assert remaining == (ex2,)
    assert len(resolved) == 1 and resolved[0][0] == ex1


def test_approved_rules_expire_and_can_be_revoked():
    creator, approver, revoker = uuid4(), uuid4(), uuid4()
    now = datetime.now(timezone.utc)
    draft = BusinessRule(tenant_id=uuid4(), kind=RuleKind.SUPPLIER_PO_EXEMPTION,
        target_id="SUP-1", rationale="Temporary exemption", created_by=creator,
        created_at=now - timedelta(seconds=1), expires_at=now + timedelta(days=10))
    approved = approve_rule(draft, approver, approved_at=now)
    revoked = revoke_rule(approved, revoker, revoked_at=now + timedelta(minutes=1))
    assert revoked.status == RuleStatus.REVOKED
    assert revoked.revoked_by == revoker


def test_expired_rule_is_not_applied():
    invoice, _, _ = graph()
    ex = ReconciliationException(tenant_id=invoice.tenant_id, invoice_id=invoice.id,
        code=ExceptionCode.MISSING_PO, severity=Severity.WARNING,
        message="No PO", rule_key="po.missing", supplier_id="SUP-1")
    created = datetime.now(timezone.utc) - timedelta(days=3)
    draft = BusinessRule(tenant_id=invoice.tenant_id, kind=RuleKind.SUPPLIER_PO_EXEMPTION,
        target_id="SUP-1", rationale="Temporary exemption", created_by=uuid4(),
        created_at=created, expires_at=created + timedelta(days=1))
    approved = approve_rule(draft, uuid4(), approved_at=created + timedelta(seconds=1))
    remaining, resolved = apply_approved_rules((ex,), (approved,), at=datetime.now(timezone.utc))
    assert remaining == (ex,) and not resolved


def test_approved_rule_must_have_expiry():
    creator, approver = uuid4(), uuid4()
    draft = BusinessRule(tenant_id=uuid4(), kind=RuleKind.SUPPLIER_PO_EXEMPTION,
        target_id="SUP-1", rationale="Temporary exemption", created_by=creator)
    with pytest.raises(ValueError, match="future expiry"):
        approve_rule(draft, approver)


def test_price_rule_only_resolves_matching_po_line_and_variance():
    invoice, po, _ = graph()
    ex = ReconciliationException(tenant_id=invoice.tenant_id, invoice_id=invoice.id,
        code=ExceptionCode.PRICE_VARIANCE, severity=Severity.WARNING,
        message="Price difference", rule_key="price.variance",
        purchase_order_line_id=po.lines[0].id, expected="100", actual="103")
    draft = BusinessRule(tenant_id=invoice.tenant_id, kind=RuleKind.PO_LINE_PRICE_TOLERANCE,
        target_id=str(po.lines[0].id), max_variance_percent=Decimal("0.05"),
        rationale="Negotiated supplier-specific tolerance", created_by=uuid4(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=30))
    approved = approve_rule(draft, uuid4())
    remaining, resolved = apply_approved_rules((ex,), (approved,))
    assert not remaining and len(resolved) == 1


def test_price_rule_does_not_resolve_above_limit():
    invoice, po, _ = graph()
    ex = ReconciliationException(tenant_id=invoice.tenant_id, invoice_id=invoice.id,
        code=ExceptionCode.PRICE_VARIANCE, severity=Severity.WARNING,
        message="Price difference", rule_key="price.variance",
        purchase_order_line_id=po.lines[0].id, expected="100", actual="109")
    draft = BusinessRule(tenant_id=invoice.tenant_id, kind=RuleKind.PO_LINE_PRICE_TOLERANCE,
        target_id=str(po.lines[0].id), max_variance_percent=Decimal("0.05"),
        rationale="Negotiated supplier-specific tolerance", created_by=uuid4(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=30))
    approved = approve_rule(draft, uuid4())
    remaining, resolved = apply_approved_rules((ex,), (approved,))
    assert remaining == (ex,) and not resolved


def test_duplicate_candidates_and_bank_account_changes_are_never_rule_cleared():
    invoice, _, _ = graph()
    creator, approver = uuid4(), uuid4()
    draft = BusinessRule(tenant_id=invoice.tenant_id,
        kind=RuleKind.ONE_TIME_EXCEPTION_RESOLUTION, target_id="specific-case",
        rationale="Attempted one-time clearing", created_by=creator,
        expires_at=datetime.now(timezone.utc) + timedelta(days=1))
    approved = approve_rule(draft, approver)
    duplicate = ReconciliationException(tenant_id=invoice.tenant_id, invoice_id=invoice.id,
        code=ExceptionCode.DUPLICATE_CANDIDATE, severity=Severity.HIGH,
        message="Possible duplicate", rule_key="duplicate.candidate")
    bank_change = ReconciliationException(tenant_id=invoice.tenant_id, invoice_id=invoice.id,
        code=ExceptionCode.BANK_ACCOUNT_CHANGE, severity=Severity.CRITICAL,
        message="IBAN differs", rule_key="bank_account.change")
    remaining, resolved = apply_approved_rules((duplicate, bank_change), (approved,))
    assert remaining == (duplicate, bank_change)
    assert not resolved


def test_critical_exception_is_never_auto_resolved():
    invoice, _, _ = graph()
    ex = ReconciliationException(tenant_id=invoice.tenant_id, invoice_id=invoice.id,
        code=ExceptionCode.SUPPLIER_MISMATCH, severity=Severity.CRITICAL,
        message="Supplier conflict", rule_key="supplier.mismatch", supplier_id="SUP-1")
    draft = BusinessRule(tenant_id=invoice.tenant_id, kind=RuleKind.ONE_TIME_EXCEPTION_RESOLUTION,
        target_id=str(ex.id), source_exception_id=ex.id,
        rationale="Attempt to clear", created_by=uuid4(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=1))
    approved = approve_rule(draft, uuid4())
    remaining, resolved = apply_approved_rules((ex,), (approved,))
    assert remaining == (ex,)
    assert not resolved


def test_missing_po_reference_is_review():
    invoice, po, receipts = graph()
    invoice = invoice.model_copy(update={"purchase_order_references": ()})
    result = reconcile_invoice(invoice, (po,), receipts)
    assert result.status == MatchStatus.REVIEW
    assert any(item.code == ExceptionCode.MISSING_PO for item in result.exceptions)


def test_referenced_po_not_found_is_review():
    invoice, po, receipts = graph()
    invoice = invoice.model_copy(update={"purchase_order_references": ("PO-404",)})
    result = reconcile_invoice(invoice, (po,), receipts)
    assert result.status == MatchStatus.REVIEW
    assert any(item.code == ExceptionCode.PO_NOT_FOUND for item in result.exceptions)


def test_duplicate_po_reference_is_ambiguous():
    invoice, po, receipts = graph()
    duplicate_po = po.model_copy(update={"id": uuid4()})
    result = reconcile_invoice(invoice, (po, duplicate_po), receipts)
    assert result.status == MatchStatus.REVIEW
    assert any(item.rule_key == "po.reference_ambiguous" for item in result.exceptions)


def test_currency_mismatch_is_review():
    invoice, po, receipts = graph()
    changed = invoice.model_copy(update={"currency": Currency.CHF})
    result = reconcile_invoice(changed, (po,), receipts)
    assert result.status == MatchStatus.REVIEW
    assert any(item.code == ExceptionCode.CURRENCY_MISMATCH for item in result.exceptions)


def test_unit_mismatch_is_review():
    invoice, po, receipts = graph()
    line = invoice.lines[0].model_copy(update={"unit": "KG"})
    changed = invoice.model_copy(update={"lines": (line,)})
    result = reconcile_invoice(changed, (po,), receipts)
    assert result.status == MatchStatus.REVIEW
    assert any(item.code == ExceptionCode.UNIT_MISMATCH for item in result.exceptions)


def test_matching_policy_rejects_binary_float_tolerance():
    with pytest.raises((TypeError, ValidationError)):
        MatchingPolicy(price_tolerance_percent=0.05)


def test_rule_revocation_removes_resolution_authority():
    invoice, _, _ = graph()
    exception = ReconciliationException(tenant_id=invoice.tenant_id, invoice_id=invoice.id,
        code=ExceptionCode.MISSING_PO, severity=Severity.WARNING,
        message="No PO", rule_key="po.missing", supplier_id="SUP-1")
    created = datetime.now(timezone.utc) - timedelta(minutes=2)
    draft = BusinessRule(tenant_id=invoice.tenant_id, kind=RuleKind.SUPPLIER_PO_EXEMPTION,
        target_id="SUP-1", rationale="Temporary exemption", created_by=uuid4(),
        created_at=created, expires_at=created + timedelta(days=10))
    approved = approve_rule(draft, uuid4(), approved_at=created + timedelta(seconds=1))
    revoked = revoke_rule(approved, uuid4(), revoked_at=created + timedelta(minutes=1))
    remaining, resolved = apply_approved_rules((exception,), (revoked,))
    assert remaining == (exception,) and not resolved


def test_cli_example_runs(capsys):
    from invoice_intelligence.__main__ import main

    main()
    output = capsys.readouterr().out
    assert "Status: matched" in output
    assert "Exceptions: 0" in output

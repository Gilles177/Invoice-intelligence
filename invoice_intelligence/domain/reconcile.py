from collections import defaultdict
from decimal import Decimal
from collections.abc import Iterable

from .models import (
    ExceptionCode,
    GoodsReceipt,
    Invoice,
    MatchAllocation,
    MatchStatus,
    MatchingPolicy,
    PurchaseOrder,
    PurchaseOrderLine,
    ReconciliationException,
    ReconciliationResult,
    Severity,
)
from .money import quantize_money


def _issue(invoice: Invoice, code: ExceptionCode, severity: Severity, message: str,
           rule_key: str, **fields: object) -> ReconciliationException:
    return ReconciliationException(
        tenant_id=invoice.tenant_id,
        invoice_id=invoice.id,
        code=code,
        severity=severity,
        message=message,
        rule_key=rule_key,
        supplier_id=invoice.supplier_id,
        **fields,
    )


def reconcile_invoice(
    invoice: Invoice,
    purchase_orders: Iterable[PurchaseOrder],
    goods_receipts: Iterable[GoodsReceipt],
    policy: MatchingPolicy | None = None,
) -> ReconciliationResult:
    """Conservative deterministic line-level 3-way match.

    Exact line number/item code keys only. Multiple receipts are aggregated per PO line,
    and invoice quantities are aggregated across invoice lines mapped to the same PO line.
    No fuzzy matching or automatic approval is performed. Cumulative allocations across
    separate invoice documents are not yet tracked; that requires a persistent allocation ledger.
    """
    policy = policy or MatchingPolicy()
    orders = tuple(purchase_orders)
    receipts = tuple(goods_receipts)

    if any(item.tenant_id != invoice.tenant_id for item in orders + receipts):
        raise ValueError("Cross-tenant reconciliation input rejected")

    issues: list[ReconciliationException] = []
    allocations: list[MatchAllocation] = []

    if invoice.kind == "credit_note":
        issues.append(_issue(
            invoice,
            ExceptionCode.CREDIT_NOTE_REVIEW,
            Severity.WARNING,
            (
                "Credit notes require dedicated allocation semantics and manual review "
                "in this release."
            ),
            "credit_note.manual_review",
        ))
        return ReconciliationResult(invoice_id=invoice.id, status=MatchStatus.REVIEW,
                                    exceptions=tuple(issues))

    refs = set(invoice.purchase_order_references)
    if not refs:
        issues.append(_issue(invoice, ExceptionCode.MISSING_PO, Severity.WARNING,
                             "No purchase-order reference was supplied; manual review is required.",
                             "po.missing"))

    orders_by_number: dict[str, list[PurchaseOrder]] = defaultdict(list)
    for order in orders:
        if order.po_number in refs:
            orders_by_number[order.po_number].append(order)

    candidates: list[PurchaseOrder] = []
    for reference in sorted(refs):
        group = orders_by_number.get(reference, [])
        if not group:
            issues.append(_issue(invoice, ExceptionCode.PO_NOT_FOUND, Severity.HIGH,
                                 f"Referenced purchase order {reference} was not found.",
                                 "po.not_found", po_number=reference))
        elif len(group) > 1:
            issues.append(_issue(invoice, ExceptionCode.AMBIGUOUS_MATCH, Severity.HIGH,
                                 f"More than one purchase order has reference {reference}.",
                                 "po.reference_ambiguous", po_number=reference))
        else:
            candidates.append(group[0])

    for order in candidates:
        if order.supplier_id != invoice.supplier_id:
            issues.append(_issue(invoice, ExceptionCode.SUPPLIER_MISMATCH, Severity.CRITICAL,
                                 f"Supplier on invoice does not match PO {order.po_number}.",
                                 "supplier.mismatch", po_number=order.po_number,
                                 expected=order.supplier_id, actual=invoice.supplier_id))
        if order.currency != invoice.currency:
            issues.append(_issue(invoice, ExceptionCode.CURRENCY_MISMATCH, Severity.HIGH,
                                 f"Currency on invoice does not match PO {order.po_number}.",
                                 "currency.mismatch", po_number=order.po_number,
                                 expected=order.currency.value, actual=invoice.currency.value))

    if any(x.severity in {Severity.HIGH, Severity.CRITICAL} for x in issues):
        return ReconciliationResult(invoice_id=invoice.id, status=MatchStatus.REVIEW,
                                    exceptions=tuple(issues))

    index: dict[tuple[str, str], list[tuple[PurchaseOrder, PurchaseOrderLine]]] = defaultdict(list)
    for order in candidates:
        for po_line in order.lines:
            if po_line.item_code:
                index[("item", po_line.item_code.casefold())].append((order, po_line))
            index[("line", po_line.line_number.casefold())].append((order, po_line))

    mapped: list[tuple[object, PurchaseOrder, PurchaseOrderLine, tuple[object, ...]]] = []
    for invoice_line in invoice.lines:
        matches: dict[str, tuple[PurchaseOrder, PurchaseOrderLine]] = {}
        if invoice_line.supplier_item_code:
            item_key = ("item", invoice_line.supplier_item_code.casefold())
            for order, po_line in index.get(item_key, []):
                matches[str(po_line.id)] = (order, po_line)
        if invoice_line.line_number:
            for order, po_line in index.get(("line", invoice_line.line_number.casefold()), []):
                matches[str(po_line.id)] = (order, po_line)

        if len(matches) != 1:
            ambiguous = bool(matches)
            issues.append(_issue(
                invoice,
                ExceptionCode.AMBIGUOUS_MATCH if ambiguous else ExceptionCode.UNKNOWN_ITEM,
                Severity.WARNING,
                (
                    "Invoice line has multiple PO-line candidates; manual mapping is required."
                    if ambiguous
                    else "Invoice line could not be mapped by exact line number or item code."
                ),
                "line.ambiguous" if ambiguous else "line.unknown",
                invoice_line_id=invoice_line.id,
            ))
            continue

        order, po_line = next(iter(matches.values()))
        if invoice_line.unit.casefold() != po_line.unit.casefold():
            issues.append(_issue(
                invoice,
                ExceptionCode.UNIT_MISMATCH,
                Severity.WARNING,
                "Invoice and PO units differ; an approved unit conversion is required.",
                "unit.mismatch",
                po_number=order.po_number,
                invoice_line_id=invoice_line.id,
                purchase_order_line_id=po_line.id,
                expected=po_line.unit,
                actual=invoice_line.unit,
            ))
            continue

        expected_net = quantize_money(invoice_line.quantity * po_line.unit_price)
        allowed_variance = abs(expected_net) * policy.price_tolerance_percent
        if abs(invoice_line.net_amount - expected_net) > allowed_variance:
            issues.append(_issue(
                invoice,
                ExceptionCode.PRICE_VARIANCE,
                Severity.WARNING,
                "Invoice line net amount differs from quantity × PO unit price beyond tolerance.",
                "price.variance",
                po_number=order.po_number,
                invoice_line_id=invoice_line.id,
                purchase_order_line_id=po_line.id,
                expected=str(expected_net),
                actual=str(invoice_line.net_amount),
            ))

        related_receipts = [
            receipt for receipt in receipts
            if receipt.po_number == order.po_number and receipt.supplier_id == order.supplier_id
        ]
        receipt_lines = tuple(
            line for receipt in related_receipts for line in receipt.lines
            if line.purchase_order_line_id == po_line.id
        )
        mapped.append((invoice_line, order, po_line, receipt_lines))

    # Aggregate billed quantities per PO line before checking either ordered or received quantity.
    grouped: dict[
        str,
        list[tuple[object, PurchaseOrder, PurchaseOrderLine, tuple[object, ...]]],
    ] = defaultdict(list)
    for entry in mapped:
        grouped[str(entry[2].id)].append(entry)

    for entries in grouped.values():
        first_invoice_line, order, po_line, receipt_lines = entries[0]
        cumulative_billed = sum((entry[0].quantity for entry in entries), Decimal("0"))
        received_quantity = sum((line.received_quantity for line in receipt_lines), Decimal("0"))

        if cumulative_billed > po_line.ordered_quantity + policy.quantity_tolerance_absolute:
            issues.append(_issue(
                invoice,
                ExceptionCode.QUANTITY_OVER_ORDER,
                Severity.HIGH,
                "Cumulative invoice quantity mapped to this PO line exceeds the ordered quantity.",
                "quantity.over_order",
                po_number=order.po_number,
                invoice_line_id=first_invoice_line.id,
                purchase_order_line_id=po_line.id,
                expected=str(po_line.ordered_quantity),
                actual=str(cumulative_billed),
            ))

        if (policy.require_receipt_for_goods and order.requires_goods_receipt
                and cumulative_billed > received_quantity + policy.quantity_tolerance_absolute):
            issues.append(_issue(
                invoice, ExceptionCode.MISSING_RECEIPT_EVIDENCE, Severity.WARNING,
                (
                    "Cumulative invoice quantity exceeds receipt evidence. It may indicate an "
                    "unrecorded or partial delivery; it is not proof of non-delivery."
                ),
                "receipt.insufficient_evidence", po_number=order.po_number,
                invoice_line_id=first_invoice_line.id,
                purchase_order_line_id=po_line.id,
                expected=str(received_quantity), actual=str(cumulative_billed),
            ))

        for invoice_line, _mapped_order, _mapped_po_line, _mapped_receipts in entries:
            allocations.append(MatchAllocation(
                invoice_line_id=invoice_line.id,
                purchase_order_line_id=po_line.id,
                receipt_line_ids=tuple(line.id for line in receipt_lines),
                invoice_quantity=invoice_line.quantity,
                cumulative_invoice_quantity=cumulative_billed,
                ordered_quantity=po_line.ordered_quantity,
                receipt_evidenced_quantity=received_quantity,
                expected_net_amount=quantize_money(invoice_line.quantity * po_line.unit_price),
                invoice_net_amount=invoice_line.net_amount,
            ))

    status = (
        MatchStatus.REVIEW
        if issues or len(allocations) != len(invoice.lines)
        else MatchStatus.MATCHED
    )
    return ReconciliationResult(invoice_id=invoice.id, status=status,
                                allocations=tuple(allocations), exceptions=tuple(issues))

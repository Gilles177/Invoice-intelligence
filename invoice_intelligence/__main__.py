from datetime import date
from uuid import uuid4

from invoice_intelligence.domain.models import (
    Currency, GoodsReceipt, GoodsReceiptLine, Invoice, InvoiceLine,
    PurchaseOrder, PurchaseOrderLine,
)
from invoice_intelligence.domain.reconcile import reconcile_invoice


def main() -> None:
    tenant = uuid4()
    po_line = PurchaseOrderLine(
        line_number="10", item_code="SKU-100", description="Industrial fasteners",
        ordered_quantity="100", unit="EA", unit_price="2.50", net_amount="250.00",
    )
    po = PurchaseOrder(
        tenant_id=tenant, supplier_id="SUP-001", po_number="PO-1001",
        currency=Currency.EUR, issued_on=date(2026, 12, 1), lines=(po_line,),
    )
    receipts = (
        GoodsReceipt(
            tenant_id=tenant, supplier_id="SUP-001", po_number="PO-1001",
            received_on=date(2026, 12, 2),
            lines=(GoodsReceiptLine(purchase_order_line_id=po_line.id, received_quantity="40"),),
        ),
        GoodsReceipt(
            tenant_id=tenant, supplier_id="SUP-001", po_number="PO-1001",
            received_on=date(2026, 12, 3),
            lines=(GoodsReceiptLine(purchase_order_line_id=po_line.id, received_quantity="60"),),
        ),
    )
    line = InvoiceLine(
        line_number="10", supplier_item_code="SKU-100", description="Industrial fasteners",
        quantity="100", unit="EA", unit_price="2.50", net_amount="250.00",
    )
    invoice = Invoice(
        tenant_id=tenant, supplier_id="SUP-001", invoice_number="INV-1001",
        issue_date=date(2026, 12, 4), currency=Currency.EUR,
        purchase_order_references=("PO-1001",), net_amount="250.00", tax_amount="47.50",
        gross_amount="297.50", lines=(line,),
    )
    result = reconcile_invoice(invoice, (po,), receipts)
    print("Status:", result.status.value)
    print("Allocations:", len(result.allocations))
    print("Exceptions:", len(result.exceptions))
    for item in result.exceptions:
        print(f"- {item.severity.value}: {item.message}")


if __name__ == "__main__":
    main()

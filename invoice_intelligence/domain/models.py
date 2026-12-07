from datetime import date, datetime, timezone
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .money import Money, Quantity


class DomainModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class Currency(StrEnum):
    EUR = "EUR"
    CHF = "CHF"


class DocumentKind(StrEnum):
    INVOICE = "invoice"
    CREDIT_NOTE = "credit_note"


class MatchStatus(StrEnum):
    MATCHED = "matched"
    REVIEW = "review"


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    HIGH = "high"
    CRITICAL = "critical"


class ExceptionCode(StrEnum):
    CREDIT_NOTE_REVIEW = "credit_note_review"
    DUPLICATE_CANDIDATE = "duplicate_candidate"
    BANK_ACCOUNT_CHANGE = "bank_account_change"
    MISSING_PO = "missing_po"
    PO_NOT_FOUND = "po_not_found"
    SUPPLIER_MISMATCH = "supplier_mismatch"
    CURRENCY_MISMATCH = "currency_mismatch"
    UNKNOWN_ITEM = "unknown_item"
    AMBIGUOUS_MATCH = "ambiguous_match"
    UNIT_MISMATCH = "unit_mismatch"
    PRICE_VARIANCE = "price_variance"
    QUANTITY_OVER_ORDER = "quantity_over_order"
    MISSING_RECEIPT_EVIDENCE = "missing_receipt_evidence"


class InvoiceLine(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    line_number: str | None = None
    supplier_item_code: str | None = None
    description: str = ""
    quantity: Quantity = Field(gt=0)
    unit: str
    unit_price: Money
    net_amount: Money


class Invoice(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    supplier_id: str
    invoice_number: str
    issue_date: date
    currency: Currency
    kind: DocumentKind = DocumentKind.INVOICE
    purchase_order_references: tuple[str, ...] = ()
    net_amount: Money
    tax_amount: Money
    gross_amount: Money
    lines: tuple[InvoiceLine, ...]
    received_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    document_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def validate_totals(self) -> "Invoice":
        if (self.net_amount + self.tax_amount).quantize(Decimal("0.01")) != self.gross_amount:
            raise ValueError("gross_amount must equal net_amount + tax_amount rounded to cents")
        if not self.lines:
            raise ValueError("At least one invoice line is required for line-level matching")
        return self


class PurchaseOrderLine(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    line_number: str
    item_code: str | None = None
    description: str = ""
    ordered_quantity: Quantity = Field(gt=0)
    unit: str
    unit_price: Money
    net_amount: Money


class PurchaseOrder(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    supplier_id: str
    po_number: str
    currency: Currency
    issued_on: date
    lines: tuple[PurchaseOrderLine, ...]
    requires_goods_receipt: bool = True


class GoodsReceiptLine(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    purchase_order_line_id: UUID
    received_quantity: Quantity = Field(gt=0)


class GoodsReceipt(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    supplier_id: str
    po_number: str
    received_on: date
    lines: tuple[GoodsReceiptLine, ...]


class MatchingPolicy(DomainModel):
    price_tolerance_percent: Quantity = Decimal("0.02")
    quantity_tolerance_absolute: Quantity = Decimal("0")
    require_receipt_for_goods: bool = True

    @model_validator(mode="after")
    def validate_tolerances(self) -> "MatchingPolicy":
        if not Decimal("0") <= self.price_tolerance_percent <= Decimal("1"):
            raise ValueError("price_tolerance_percent must be between 0 and 1")
        if self.quantity_tolerance_absolute < 0:
            raise ValueError("quantity_tolerance_absolute cannot be negative")
        return self


class ReconciliationException(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    invoice_id: UUID
    code: ExceptionCode
    severity: Severity
    message: str
    rule_key: str
    supplier_id: str | None = None
    po_number: str | None = None
    invoice_line_id: UUID | None = None
    purchase_order_line_id: UUID | None = None
    expected: str | None = None
    actual: str | None = None


class MatchAllocation(DomainModel):
    invoice_line_id: UUID
    purchase_order_line_id: UUID
    receipt_line_ids: tuple[UUID, ...] = ()
    invoice_quantity: Quantity
    cumulative_invoice_quantity: Quantity
    ordered_quantity: Quantity
    receipt_evidenced_quantity: Quantity
    expected_net_amount: Money
    invoice_net_amount: Money


class ReconciliationResult(DomainModel):
    invoice_id: UUID
    status: MatchStatus
    allocations: tuple[MatchAllocation, ...] = ()
    exceptions: tuple[ReconciliationException, ...] = ()
    algorithm_version: str = "0.1.0"
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

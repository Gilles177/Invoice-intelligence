from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import Field, field_validator, model_validator

from .models import DomainModel, ExceptionCode, ReconciliationException, Severity
from .money import Quantity, to_decimal


class RuleKind(StrEnum):
    SUPPLIER_PO_EXEMPTION = "supplier_po_exemption"
    PURCHASE_ORDER_GRN_EXEMPTION = "purchase_order_grn_exemption"
    PO_LINE_PRICE_TOLERANCE = "po_line_price_tolerance"
    ONE_TIME_EXCEPTION_RESOLUTION = "one_time_exception_resolution"


class RuleStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    REVOKED = "revoked"


class BusinessRule(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    version: int = Field(default=1, ge=1)
    kind: RuleKind
    target_id: str = Field(min_length=1)
    rationale: str = Field(min_length=5)
    max_variance_percent: Quantity | None = None
    source_exception_id: UUID | None = None
    created_by: UUID
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    approved_by: UUID | None = None
    approved_at: datetime | None = None
    revoked_by: UUID | None = None
    revoked_at: datetime | None = None
    status: RuleStatus = RuleStatus.DRAFT
    expires_at: datetime | None = None

    @field_validator("created_at", "approved_at", "revoked_at", "expires_at")
    @classmethod
    def timestamps_must_be_timezone_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError("Rule timestamps must be timezone-aware")
        return value

    @model_validator(mode="after")
    def validate_governance(self):
        if self.status in {RuleStatus.APPROVED, RuleStatus.REVOKED}:
            if self.approved_by is None or self.approved_at is None:
                raise ValueError("Approved/revoked rule requires approver identity and timestamp")
            if self.approved_by == self.created_by:
                raise ValueError("Rule creator cannot approve their own rule")
            if self.expires_at is None or self.expires_at <= self.approved_at:
                raise ValueError("Approved rule must have an expiry after approval")
        if self.status == RuleStatus.REVOKED:
            if self.revoked_by is None or self.revoked_at is None:
                raise ValueError("Revoked rule requires revoker identity and timestamp")
            if self.revoked_at < self.approved_at:
                raise ValueError("Revocation cannot predate approval")
        if self.expires_at and self.expires_at <= self.created_at:
            raise ValueError("Rule expiry must be after creation")
        if self.kind == RuleKind.PO_LINE_PRICE_TOLERANCE:
            if self.max_variance_percent is None:
                raise ValueError("Price tolerance rules require max_variance_percent")
            pct = to_decimal(self.max_variance_percent)
            if pct < 0 or pct > 1:
                raise ValueError("max_variance_percent must be between 0 and 1")
        elif self.max_variance_percent is not None:
            raise ValueError("max_variance_percent is only valid for price tolerance rules")
        return self


def approve_rule(rule: BusinessRule, approver_id: UUID,
                 approved_at: datetime | None = None) -> BusinessRule:
    """Return a new approved rule; enforce maker-checker separation."""
    if rule.status != RuleStatus.DRAFT:
        raise ValueError("Only draft rules can be approved")
    if approver_id == rule.created_by:
        raise ValueError("A different user must approve this rule")
    approval_time = approved_at or datetime.now(timezone.utc)
    if approval_time.utcoffset() is None:
        raise ValueError("Approval timestamp must be timezone-aware")
    if approval_time < rule.created_at:
        raise ValueError("Approval timestamp cannot predate rule creation")
    if rule.expires_at is None or rule.expires_at <= approval_time:
        raise ValueError("Rule must have a future expiry before it can be approved")
    payload = rule.model_dump(mode="python")
    payload.update({
        "status": RuleStatus.APPROVED,
        "approved_by": approver_id,
        "approved_at": approval_time,
    })
    return BusinessRule.model_validate(payload)


def revoke_rule(rule: BusinessRule, revoker_id: UUID,
                revoked_at: datetime | None = None) -> BusinessRule:
    """Return a revoked copy; preserve approval metadata for history."""
    if rule.status != RuleStatus.APPROVED:
        raise ValueError("Only approved rules can be revoked")
    revoke_time = revoked_at or datetime.now(timezone.utc)
    if revoke_time.utcoffset() is None:
        raise ValueError("Revocation timestamp must be timezone-aware")
    if rule.approved_at and revoke_time < rule.approved_at:
        raise ValueError("Revocation timestamp cannot predate approval")
    payload = rule.model_dump(mode="python")
    payload.update({"status": RuleStatus.REVOKED, "revoked_by": revoker_id,
                    "revoked_at": revoke_time})
    return BusinessRule.model_validate(payload)


def rule_applies(rule: BusinessRule, exception: ReconciliationException,
                 at: datetime | None = None) -> bool:
    now = at or datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise ValueError("Rule evaluation time must be timezone-aware")
    if rule.status != RuleStatus.APPROVED or rule.tenant_id != exception.tenant_id:
        return False
    if rule.approved_at and rule.approved_at > now:
        return False
    if rule.expires_at and rule.expires_at <= now:
        return False
    # Critical exceptions are never silently cleared by this rule system.
    if exception.severity == Severity.CRITICAL:
        return False
    if exception.code in {ExceptionCode.DUPLICATE_CANDIDATE, ExceptionCode.BANK_ACCOUNT_CHANGE}:
        return False

    if rule.kind == RuleKind.SUPPLIER_PO_EXEMPTION:
        return (
            exception.code == ExceptionCode.MISSING_PO
            and exception.supplier_id == rule.target_id
        )
    if rule.kind == RuleKind.PURCHASE_ORDER_GRN_EXEMPTION:
        return (exception.code == ExceptionCode.MISSING_RECEIPT_EVIDENCE
                and exception.po_number == rule.target_id)
    if rule.kind == RuleKind.PO_LINE_PRICE_TOLERANCE:
        if (exception.code != ExceptionCode.PRICE_VARIANCE
                or str(exception.purchase_order_line_id) != rule.target_id
                or not exception.expected or not exception.actual):
            return False
        expected = abs(Decimal(exception.expected))
        if expected == 0:
            return False
        variance = abs(Decimal(exception.actual) - Decimal(exception.expected)) / expected
        maximum = to_decimal(rule.max_variance_percent)
        return variance <= maximum
    if rule.kind == RuleKind.ONE_TIME_EXCEPTION_RESOLUTION:
        return exception.id == rule.source_exception_id and exception.id is not None
    return False


def apply_approved_rules(
    exceptions: tuple[ReconciliationException, ...] | list[ReconciliationException],
    rules: tuple[BusinessRule, ...] | list[BusinessRule],
    at: datetime | None = None,
) -> tuple[
    tuple[ReconciliationException, ...],
    tuple[tuple[ReconciliationException, BusinessRule], ...],
]:
    """Partition exceptions without mutating source records; first matching approved rule wins."""
    remaining, resolved = [], []
    for exception in exceptions:
        match = next((rule for rule in rules if rule_applies(rule, exception, at)), None)
        if match is None:
            remaining.append(exception)
        else:
            resolved.append((exception, match))
    return tuple(remaining), tuple(resolved)

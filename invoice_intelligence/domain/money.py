from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator

CENT = Decimal("0.01")


def to_decimal(value: object) -> Decimal:
    """Convert exact input to Decimal; reject floats before Pydantic can coerce them."""
    if isinstance(value, (bool, float)):
        raise TypeError("Use Decimal, string, or integer for financial values; float is forbidden.")
    if not isinstance(value, (Decimal, str, int)):
        raise TypeError("Expected Decimal, string, or integer.")
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Invalid decimal value.") from exc
    if not result.is_finite():
        raise ValueError("Decimal value must be finite.")
    return result


def quantize_money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


Money = Annotated[Decimal, BeforeValidator(to_decimal), AfterValidator(quantize_money)]
Quantity = Annotated[Decimal, BeforeValidator(to_decimal)]

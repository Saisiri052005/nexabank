from decimal import Decimal, InvalidOperation


def format_inr(amount, include_code=False):
    try:
        value = Decimal(str(amount))
    except (InvalidOperation, ValueError):
        raise ValueError("Amount must be a finite decimal value.") from None
    if not value.is_finite():
        raise ValueError("Amount must be a finite decimal value.")

    value = value.quantize(Decimal("0.01"))
    sign = "−" if value < 0 else ""
    whole, fraction = f"{abs(value):.2f}".split(".")
    if len(whole) > 3:
        trailing = whole[-3:]
        leading = whole[:-3]
        pairs = []
        while leading:
            pairs.insert(0, leading[-2:])
            leading = leading[:-2]
        whole = ",".join((*pairs, trailing))

    formatted = f"{sign}₹{whole}.{fraction}"
    return f"{formatted} INR" if include_code else formatted

from decimal import Decimal, InvalidOperation

PAISE = 100


def parse_paise(value):
    """Parse a rupee amount such as "100.00" into integer paise."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError("amount")
    text = str(value).strip().replace("Rs", "").replace("\u20b9", "").strip()
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ValueError("amount") from None
    if not number.is_finite():
        raise ValueError("amount")
    paise = number * PAISE
    if paise != paise.to_integral_value():
        raise ValueError("amount")
    return int(paise)


def format_paise(paise):
    return f"{paise // PAISE}.{paise % PAISE:02d}"

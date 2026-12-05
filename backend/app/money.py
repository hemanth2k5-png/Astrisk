"""Rupee amounts: rounding and the amount in words (Indian numbering)."""

from decimal import ROUND_HALF_UP, Decimal

_ONES = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen"
).split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def to_money(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _below_hundred(n: int) -> str:
    if n < 20:
        return _ONES[n]
    tens, ones = divmod(n, 10)
    return _TENS[tens] + (f"-{_ONES[ones]}" if ones else "")


def _below_thousand(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    parts = []
    if hundreds:
        parts.append(f"{_ONES[hundreds]} hundred")
    if rest:
        parts.append(_below_hundred(rest))
    return " ".join(parts)


def _integer_words(n: int) -> str:
    if n == 0:
        return "zero"
    parts = []
    for unit, size in (("crore", 10_000_000), ("lakh", 100_000), ("thousand", 1_000)):
        count, n = divmod(n, size)
        if count:
            parts.append(f"{_integer_words(count)} {unit}")
    if n:
        parts.append(_below_thousand(n))
    return " ".join(parts)


def amount_in_words(amount) -> str:
    """Decimal('2000') -> 'Rupees two thousand only'."""
    amount = to_money(amount)
    rupees = int(amount)
    paise = int((amount - rupees) * 100)
    text = f"Rupees {_integer_words(rupees)}"
    if paise:
        text += f" and {_below_hundred(paise)} paise"
    return text + " only"


def format_inr(amount) -> str:
    """Decimal('123456.5') -> '1,23,456.50' (Indian digit grouping)."""
    whole, frac = f"{to_money(amount):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{whole}.{frac}"

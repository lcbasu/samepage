"""Integer money helpers. Amounts are cents; rates are basis points (1% = 100 bps)."""


def apply_bps(amount_cents: int, bps: int) -> int:
    """amount * bps / 10000, rounded half to even, in integers only."""
    q, r = divmod(amount_cents * bps, 10000)
    if r * 2 > 10000 or (r * 2 == 10000 and q % 2 == 1):
        q += 1
    return q

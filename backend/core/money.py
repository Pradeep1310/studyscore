"""Decimal-safe money math. API/storage stay numeric (float) for compat,
but every calculation goes through Decimal(str(x)) and quantizes to 2dp,
so 0.1+0.2-style drift never reaches a claim/remittance total."""
from decimal import Decimal, ROUND_HALF_UP
CENT=Decimal("0.01")
def D(x): return Decimal(str(x if x is not None else 0))
def money(x): return float(D(x).quantize(CENT, rounding=ROUND_HALF_UP))
def add(*xs): return money(sum((D(x) for x in xs), Decimal("0")))
def sub(a,b): return money(D(a)-D(b))

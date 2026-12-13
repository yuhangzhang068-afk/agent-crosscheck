"""Statistics helpers for the benchmark (SPEC_V01 §7)."""

import math

# Two-sided 95% normal quantile.
Z_95 = 1.959963984540054


def wilson_upper(k, n, z=Z_95):
    """Upper bound of the 95% Wilson score interval for ``k`` of ``n``.

    With ``k = 0`` this answers "how bad can the rate still be, given that we
    saw none in n trials" — the honest way to report a zero false-VERIFIED count.
    """
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        raise ValueError("n must be a positive integer")
    if not isinstance(k, int) or isinstance(k, bool) or not 0 <= k <= n:
        raise ValueError("k must be an integer with 0 <= k <= n")
    z2 = z * z
    denom = n + z2
    center = (k + z2 / 2.0) / denom
    half = (z / denom) * math.sqrt(k * (n - k) / n + z2 / 4.0)
    return min(1.0, center + half)

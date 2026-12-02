"""A whole message typed as a calculator takes it: "2+2", "what is 12 * 15", "sqrt(144)".

One reading for the two places that ask: the fast lane keeps such a sum on the fast model
(``subject.fast_lane``), and a direct reply that is only its card answers it instantly,
while any other question gets its working (``tools.direct``).
"""

from __future__ import annotations

from app.modules.math.match.arithmetic import bare_arithmetic_expr
from app.modules.math.match.scan import prepare
from app.modules.math.match.written import written_arithmetic_request


def calculator_sum(text: str) -> bool:
    """The whole of ``text`` is a sum of numbers, written as a calculator or in words."""
    cleaned = prepare(text)
    if not cleaned:
        return False
    return (
        bare_arithmetic_expr(cleaned) is not None or written_arithmetic_request(cleaned) is not None
    )

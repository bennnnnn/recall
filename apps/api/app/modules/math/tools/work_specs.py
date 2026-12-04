"""The worked-result fences a verified block carries, read back as their specs.

The column arithmetic and the fraction working each put one result fence on the
card; the direct replies and the counting picture read it from here.
"""

from __future__ import annotations

from pydantic import BaseModel, ValidationError

from app.modules.math.schemas import ArithmeticWorkSpec, FractionWorkSpec
from app.services.solving import VerifiedMathBlock


def _only_spec[Spec: BaseModel](
    verified: VerifiedMathBlock, kind: str, model: type[Spec]
) -> Spec | None:
    """The block's one result fence of type ``kind``, read as ``model``; none for none,
    several, or one that does not read."""
    specs = [verified.canonical_fence, *verified.canonical_fences]
    candidates = [spec for spec in specs if isinstance(spec, dict) and spec.get("type") == kind]
    if len(candidates) != 1:
        return None
    try:
        return model.model_validate(candidates[0])
    except ValidationError:
        return None


def arithmetic_work_spec(verified: VerifiedMathBlock) -> ArithmeticWorkSpec | None:
    return _only_spec(verified, "arithmetic", ArithmeticWorkSpec)


def fraction_work_spec(verified: VerifiedMathBlock) -> FractionWorkSpec | None:
    return _only_spec(verified, "fraction", FractionWorkSpec)

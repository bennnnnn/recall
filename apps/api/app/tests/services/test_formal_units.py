"""Written unit powers keep their dimensions through the formal solver's parser."""

import pytest
from pint.errors import DimensionalityError

from app.services.formal.maths import as_quantity


@pytest.mark.parametrize(
    ("written", "canonical", "factor"),
    [
        ("m/s²", "m/s**2", 1),
        ("cm³", "m**3", 1e-6),
        ("mm²", "m**2", 1e-6),
        ("kg m s⁻²", "N", 1),
        ("s⁻¹²", "s**-12", 1),
        ("m/s^2", "m/s**2", 1),
        ("J/kg·K", "J/(kg*K)", 1),
        ("μm²", "m**2", 1e-12),
    ],
)
def test_written_powers_convert_with_their_dimension(
    written: str, canonical: str, factor: float
) -> None:
    assert as_quantity(1, written).to(canonical).magnitude == pytest.approx(factor)


def test_area_cannot_be_converted_to_volume() -> None:
    with pytest.raises(DimensionalityError):
        as_quantity(1, "cm²").to(as_quantity(1, "cm³").units)

"""Which model writes a question down as maths: never one of the reply's company.

Two readings by one company's models can share one misreading, so a reading counts as
independent of the reply, and a tie-break as independent of both, only between companies
(``model_catalog.company``; an alias that names none is no company's and never counts):

- ``first_reader``: the setup lane (``ROUTING.physics_setup``), or its second
  (``physics_setup_second``) when the setup lane's company wrote the reply. A green check
  on a card needs the reading's company to differ from the reply's (``chat.formal_turn``).
- ``tiebreak_reader``: for a worked card the first reading contests (``chat.formal_tiebreak``),
  the first of the three reader lanes whose company is neither the reply's nor the first
  reader's (``physics_setup_third`` for a DeepSeek reply read first by Claude Haiku). With
  none there is no tie-break, and the reply stands, unchecked: a model's second reading of
  its own reading is no settlement (review of #3129).
"""

from __future__ import annotations

from app.models.model_catalog import company
from app.models.routing_lanes import ROUTING


def _readers() -> tuple[str, str, str]:
    return ROUTING.physics_setup, ROUTING.physics_setup_second, ROUTING.physics_setup_third


def first_reader(reply: str | None) -> str:
    """The model that writes the question down beside the reply ``reply`` writes."""
    first, second, _ = _readers()
    replied = company(reply)
    if replied is not None and company(first) == replied and company(second) != replied:
        return second
    return first


def tiebreak_reader(reply: str | None, first: str | None) -> str | None:
    """The reader of a second reading, of a company neither ``reply``'s nor ``first``'s; None
    when either has no company or no reader lane is of a third one."""
    taken = {company(reply), company(first)}
    if None in taken:
        return None
    for alias in _readers():
        if company(alias) not in taken | {None}:
            return alias
    return None

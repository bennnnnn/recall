from unittest.mock import patch

import pytest


@pytest.fixture
def quoting_model():
    """A mocked op written without a quote stands for a model that quoted the user line
    stating it, as their own life, or for a delete or mute the line asking for it: these
    tests are about what a pass does with a fact the user did state (``test_grounding``
    and ``test_removal_ops`` hold the quote checks themselves)."""
    from app.modules.memory import extraction_workflow
    from app.modules.memory.grounding import grounded_source

    compose = extraction_workflow.compose_writes

    def quoted(snapshot, lines, asks, ops, **kwargs):
        sources = kwargs.get("sources") or ()

        def line_for(op):
            for line in sources:
                if grounded_source(
                    quote=line.text,
                    fact=op.text,
                    stated_as="own_life",
                    about="user",
                    lines=sources,
                    explicit_remember=False,
                ):
                    return line.text
            return sources[-1].text if sources else None

        # A delete or mute quotes the line that asks for it (the newest).
        ops = [
            op
            if op.quote
            else op.model_copy(update={"quote": sources[-1].text if sources else None})
            if op.op in {"delete", "mute"}
            else op.model_copy(
                update={"quote": line_for(op), "stated_as": "own_life", "about": "user"}
            )
            for op in ops
        ]
        return compose(snapshot, lines, asks, ops, **kwargs)

    with patch.object(extraction_workflow, "compose_writes", quoted):
        yield

"""A figure can have several valid views until the reply chooses one."""


class FigureChoice(str):
    """Keep the default fence for preview and duplicate checks until finalization."""

    def for_reply(self, text: str) -> str | None:
        return self

    def without_duplicates(self, text: str, selected: str) -> str:
        """Called only when the selected figure will actually be attached."""
        return text

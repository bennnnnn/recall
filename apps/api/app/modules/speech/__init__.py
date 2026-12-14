"""Speech-to-text, text-to-speech, and live talk.

Importing a submodule must not pull the other product's service graph.
"""

# What other modules may import from speech beyond its public files: the pure language
# read chat routing asks of a message (``text_language``).
_MODULE_EXPORTS = ("text_language",)

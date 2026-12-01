"""What every OpenRouter request asks of the provider it reaches: keep none of it.

``provider.data_collection: "deny"`` routes a request only to providers that neither store
it beyond the call nor train on it (OpenRouter's provider routing). Every OpenRouter call
Recall makes sends it: chat, structured and tool completions, vision, embeddings, images,
read-aloud (Kokoro), transcription and the Decider. Measured 2026-11-30, every catalog
alias still had an eligible provider under it.

``zdr: true`` (zero data retention only) is not sent: Qwen3.7 Flash (the title, memory and
photo models) is served only by Alibaba, which is not ZDR, FLUX.2 has no ZDR endpoint, and
Qwen3.8 Flash would keep one small provider. The account's privacy settings are the other
half (docs/PRODUCTION.md, "OpenRouter privacy").
"""

from __future__ import annotations

from typing import Final

# Merged last, so no routing option given beside it can turn it off.
_NO_DATA_COLLECTION: Final = {"data_collection": "deny"}


def provider_preferences(**routing: object) -> dict[str, object]:
    """OpenRouter's ``provider`` object: ``routing`` (order, sort, …) and no data collection."""
    return {**routing, **_NO_DATA_COLLECTION}

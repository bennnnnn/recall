"""A reported shared link: found by its URL or id, deleted through sharing's own delete."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.admin_console import links
from app.modules.sharing import service as sharing_service

from .seed import seed

_ID = "AbCdEfGhIjKlMnOpQrStUv"


@pytest.mark.parametrize(
    "reported, expected",
    [
        (_ID, _ID),
        (f"  https://getraylem.com/s/{_ID}  ", _ID),
        (f"https://getraylem.com/s/{_ID}/", _ID),
        (f"https://api.example.com/s/{_ID}?ref=share_page#top", _ID),
        # Pasted from an email or a message (review of #3148).
        (f"<https://getraylem.com/s/{_ID}>", _ID),
        (f"See https://getraylem.com/s/{_ID}.".split(" ", 1)[1], _ID),
        (f"(https://getraylem.com/s/{_ID})", _ID),
        (f'"{_ID}",', _ID),
        (f"https://getraylem.com/s/{_ID}).", _ID),
        # Apple Mail's curly quotes, a guillemet, a non-breaking space (review of #3148).
        (f"\u201chttps://getraylem.com/s/{_ID}\u201d", _ID),
        (f"\u2018{_ID}\u2019", _ID),
        (f"\u00abhttps://getraylem.com/s/{_ID}\u00bb", _ID),
        (f"https://getraylem.com/s/{_ID}\u00a0", _ID),
        # A link id may end in the "-" or "_" of its alphabet: those stay.
        (f"{_ID[:-1]}-", f"{_ID[:-1]}-"),
        (f"\u201c{_ID[:-1]}_\u201d", f"{_ID[:-1]}_"),
        ("https://getraylem.com/s/", None),
        ("https://getraylem.com", None),
        ("short", None),
        ("not an id at all, with spaces", None),
        ("", None),
    ],
)
def test_share_id_of_reads_the_id_from_a_url_or_bare(reported: str, expected: str | None) -> None:
    assert links.share_id_of(reported) == expected


async def test_find_link_names_its_title_and_sharer(db_session: AsyncSession) -> None:
    seeded = await seed(db_session)

    link = await links.find_link(db_session, seeded.share_id)

    assert link is not None
    assert (link.share_id, link.title, link.user_id, link.email) == (
        seeded.share_id,
        "Rent letter",
        seeded.pro_id,
        seeded.pro_email,
    )
    assert await links.find_link(db_session, _ID) is None


async def test_delete_link_goes_through_sharings_delete_as_its_sharer(
    db_session: AsyncSession,
) -> None:
    seeded = await seed(db_session)

    with patch.object(
        sharing_service, "delete_share", wraps=sharing_service.delete_share
    ) as delete_share:
        assert await links.delete_link(db_session, seeded.share_id) is True

    delete_share.assert_awaited_once_with(db_session, seeded.pro_id, seeded.share_id)
    assert await sharing_service.public_share(db_session, seeded.share_id) is None
    assert await links.find_link(db_session, seeded.share_id) is None


async def test_delete_link_of_one_gone_says_so(db_session: AsyncSession) -> None:
    seeded = await seed(db_session)
    await links.delete_link(db_session, seeded.share_id)

    assert await links.delete_link(db_session, seeded.share_id) is False


async def test_delete_link_deleted_by_its_sharer_meanwhile_says_so(
    db_session: AsyncSession,
) -> None:
    seeded = await seed(db_session)
    gone = sharing_service.ShareNotFoundError("Shared link not found")

    with patch.object(sharing_service, "delete_share", side_effect=gone):
        assert await links.delete_link(db_session, seeded.share_id) is False

"""Test databases in SQLite give an id back as the text it was stored as."""

import uuid

import pytest
from sqlalchemy import Column, MetaData, Table, create_engine, select
from sqlalchemy.dialects.postgresql import UUID


@pytest.mark.parametrize(
    "written",
    ["1e999999-0000-4000-8000-000000000000", "12345678-1234-4234-8234-123456789012"],
)
def test_an_id_that_looks_like_a_number_stays_an_id(written: str) -> None:
    """``1e9999…`` came back as infinity and failed whichever test drew it (2026-12-26)."""
    table = Table("things", MetaData(), Column("id", UUID(as_uuid=True), primary_key=True))
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        table.create(connection)
        connection.execute(table.insert().values(id=uuid.UUID(written)))
        assert connection.scalar(select(table.c.id)) == uuid.UUID(written)

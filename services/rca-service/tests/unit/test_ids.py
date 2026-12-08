from uuid import UUID

from rca.core.ids import parse_uuid


def test_parse_uuid_reads_a_uuid_and_gives_none_for_anything_else():
    text = "3f2b8c1e-0000-4000-8000-000000000000"
    assert parse_uuid(text) == UUID(text)
    for bad in ("", "not-a-uuid", "3f2b8c1e", "../users", "3f2b8c1e-0000-4000-8000-00000000000g"):
        assert parse_uuid(bad) is None

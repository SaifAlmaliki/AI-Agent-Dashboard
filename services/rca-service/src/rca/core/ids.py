from uuid import UUID


def parse_uuid(value: str) -> UUID | None:
    """The id as a UUID, or None for text that can't be one: callers answer 404 for both that
    and an unknown id, so a malformed path never reaches the database as a bad cast."""
    try:
        return UUID(value)
    except ValueError:
        return None

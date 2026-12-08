from datetime import UTC, datetime
from types import SimpleNamespace

from rca.core.app_model import AppModel


class Sample(AppModel):
    created_at: datetime
    display_name: str


def test_fields_are_camel_case_on_the_wire():
    sample = Sample(created_at=datetime(2026, 1, 1, tzinfo=UTC), display_name="Ada")
    assert set(sample.model_dump(by_alias=True)) == {"createdAt", "displayName"}


def test_models_accept_python_names_aliases_and_attributes():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    by_name = Sample(created_at=now, display_name="Ada")
    by_alias = Sample.model_validate({"createdAt": now, "displayName": "Ada"})
    row = SimpleNamespace(created_at=now, display_name="Ada")
    assert by_name == by_alias == Sample.model_validate(row)

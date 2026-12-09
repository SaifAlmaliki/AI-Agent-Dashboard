import pytest
from pydantic import TypeAdapter, ValidationError

from rca.core.appearance import Background

background = TypeAdapter(Background)
GRADIENT = {"kind": "gradient", "from": "#1d4ed8", "to": "#0891b2", "angle": 135}


def test_every_background_kind_reads_and_writes_the_same_keys():
    for raw in (
        {"kind": "theme"},
        {"kind": "solid", "color": "#0F172A"},
        GRADIENT,
        {"kind": "image", "url": "https://example.com/a.jpg", "dim": 40},
    ):
        assert background.dump_python(background.validate_python(raw), by_alias=True) == raw


def test_a_background_refuses_what_the_widget_and_dashboard_schemas_refuse():
    for raw in (
        {"kind": "plaid"},
        {"kind": "solid", "color": "red"},
        {**GRADIENT, "angle": 361},
        {**GRADIENT, "angle": 90.5},
        {"kind": "image", "url": "http://example.com/a.jpg", "dim": 0},
        {"kind": "image", "url": "https://example.com/a.jpg", "dim": 86},
    ):
        with pytest.raises(ValidationError):
            background.validate_python(raw)

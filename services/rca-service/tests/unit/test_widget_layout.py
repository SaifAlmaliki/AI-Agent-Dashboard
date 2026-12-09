import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from rca.domains.widgets.layout import (
    GRID_COLS,
    MAX_H,
    MIN_H,
    MIN_W,
    WidgetBox,
    clamp_box,
    read_box,
    size_for_box,
)

VECTORS = Path(__file__).resolve().parents[1] / "fixtures" / "layout_vectors.json"


def test_size_for_box_vectors():
    """The same rows lib/widgets/layout.test.ts runs against the TS `sizeForBox`."""
    rows = json.loads(VECTORS.read_text(encoding="utf-8"))
    assert len(rows) == (GRID_COLS - MIN_W + 1) * (MAX_H - MIN_H + 1)
    for row in rows:
        assert size_for_box(row["box"]["w"], row["box"]["h"]) == row["expected"], row


def test_clamp_box_moves_a_box_left_until_it_fits_the_columns():
    fits = WidgetBox(x=3, y=5, w=4, h=2)
    assert clamp_box(fits) == fits
    assert clamp_box(WidgetBox(x=10, y=0, w=12, h=2)) == WidgetBox(x=0, y=0, w=12, h=2)
    assert clamp_box(WidgetBox(x=9, y=1, w=4, h=8)) == WidgetBox(x=8, y=1, w=4, h=8)


def test_box_bounds_are_the_grids():
    for bad in (
        {"x": -1, "y": 0, "w": 2, "h": 2},
        {"x": 11, "y": 0, "w": 2, "h": 2},
        {"x": 0, "y": 10_001, "w": 2, "h": 2},
        {"x": 0, "y": 0, "w": 1, "h": 2},
        {"x": 0, "y": 0, "w": 13, "h": 2},
        {"x": 0, "y": 0, "w": 2, "h": 1},
        {"x": 0, "y": 0, "w": 2, "h": 9},
        {"x": 0.5, "y": 0, "w": 2, "h": 2},
        {"x": "0", "y": 0, "w": 2, "h": 2},
        {"x": 0, "y": 0, "w": 2},
    ):
        with pytest.raises(ValidationError):
            WidgetBox.model_validate(bad)
    WidgetBox.model_validate({"x": 10, "y": 10_000, "w": 12, "h": 8})


def test_read_box_is_lenient():
    assert read_box({"x": 10, "y": 0, "w": 4, "h": 2}) == WidgetBox(x=8, y=0, w=4, h=2)
    for raw in (None, {}, "box", {"x": 0, "y": 0, "w": 99, "h": 2}):
        assert read_box(raw) is None

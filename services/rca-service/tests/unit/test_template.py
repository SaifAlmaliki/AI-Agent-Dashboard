from pathlib import Path

import pytest

from rca.core.template import Scope, StackerTemplate, load_template

TEMPLATE = Path(__file__).resolve().parents[2] / "config" / "stacker.yaml"


@pytest.fixture(scope="module")
def tpl() -> StackerTemplate:
    return load_template(TEMPLATE)


def test_template_basics(tpl):
    assert tpl.area_code == "OP100"
    assert tpl.area_name == "Stacking area"
    assert tpl.site == "de.sz"
    assert tpl.stacker_count == 32
    assert tpl.alias_prefixes == ["deprecated_"]
    assert tpl.counter_tags == ["anode_cut_count", "cathode_cut_count"]
    assert tpl.counter_stall_s == 60
    assert tpl.units == {}


def test_packml_map(tpl):
    p = tpl.packml
    assert (p.state_tag, p.mode_tag) == ("machine_packml_state", "machine_packml_mode")
    assert p.running == [6]
    assert p.stopped == [2, 7, 8, 9, 10, 11]
    assert p.suspended == [1, 3, 4, 5, 12, 13, 14, 15]
    assert p.suspended_modes == [2, 3]


def test_canonical_tag_strips_deprecated(tpl):
    assert (
        tpl.canonical_tag("deprecated_e_stacking_separator_tension")
        == "e_stacking_separator_tension"
    )
    assert tpl.canonical_tag("anode_cut_count") == "anode_cut_count"


def test_canonical_tag_applies_aliases(tpl):
    aliased = tpl.model_copy(update={"aliases": {"old_name": "new_name"}})
    assert aliased.canonical_tag("old_name") == "new_name"
    assert aliased.canonical_tag("deprecated_old_name") == "new_name"


def test_station_for_tag(tpl):
    assert tpl.station_for_tag("e_stacking_separator_tension") == "E"
    assert tpl.station_for_tag("c_stacking_remain_separator_bottom") == "C"
    assert tpl.station_for_tag("d_stacking_separator_tension") == "D"
    assert tpl.station_for_tag("anode_unwinding_tension") == "A"
    assert tpl.station_for_tag("cathode_main_traction_pipe_air_speed") == "K"
    assert tpl.station_for_tag("machine_packml_state") == "M"
    assert tpl.station_for_tag("anode_production_rate") == "M"
    assert tpl.station_for_tag("something_unknown") == "M"


@pytest.mark.parametrize(
    ("text", "station"),
    [
        ("W/D stacking_Tape cutter usage count approaching upper limitGVL_D.Information061", "D"),
        ("A/Robot system failure/GVL_G.Alm_Motor000", "G"),
        ("Alarm/E-stacking_No.1 separator unwinding correction motor limit alarm", "E"),
        ("Alarm/E-stacking_No.1 separator unwinding correction motor limit alarm / DE: x", "E"),
        ("Alarm/C stacking_camera not on / DE: Stacking - Kamera nicht on /GVL_C", "C"),
        ("A/The negative belt 4 has exceeded the deviation correction range", "M"),
        ("A/The negative belt 4 has exceeded the deviation correction range/GVL_", "M"),
        ("Alarm/GVL_K.Alm001", "K"),
        ("alarm/gvl_a.something", "A"),
        ("alarm/gvl_k.something", "K"),
        ("alarm/robot system failure/gvl_g.alm_motor000", "G"),
        ("", "M"),
    ],
)
def test_station_for_alarm(tpl, text, station):
    assert tpl.station_for_alarm(text) == station


def test_scope():
    assert Scope.parse("stacking:*").matches(27)
    assert Scope.parse("stacking:7").matches(7)
    assert not Scope.parse("stacking:7").matches(12)


def test_scope_list():
    s = Scope.parse("stacking:1,13")
    assert s.matches(1) and s.matches(13) and not s.matches(7)


@pytest.mark.parametrize(
    "bad", ["", "stacking", "stacking:", "stacking:x", "stacking:1,,2", "anode:7", "stacking:0"]
)
def test_scope_rejects_garbage(bad):
    with pytest.raises(ValueError):
        Scope.parse(bad)


def test_load_template_rejects_bad_regex(tmp_path):
    bad = tmp_path / "t.yaml"
    bad.write_text(
        "area_code: X\narea_name: X\nsite: s\nstations:\n"
        "  - {code: A, name: A, tag_pattern: '(', alarm_pattern: 'x'}\n"
        "packml: {running: [6], stopped: [], suspended: [], suspended_modes: []}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=r"invalid regex '\(': .*missing \)"):
        load_template(bad)

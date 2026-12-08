from pathlib import Path

import pytest
from pydantic import ValidationError

from rca.core.clock import LATE_ALARM_WINDOW
from rca.core.template import (
    DEFAULT_ANOMALY_EXCLUDES,
    AlarmIgnoreRule,
    AnomalyConfig,
    AnomalyRule,
    EwmaParams,
    IgnoreSpec,
    Scope,
    StackerTemplate,
    ThresholdParams,
    ZScoreParams,
    load_template,
)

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


@pytest.mark.parametrize(
    "text",
    [
        "W/Duplex Detection NOT enabled",
        "Alarm/C stacking_camera is not turned on",
        "Information/C stacking_duplex detection not enabled"
        " / DE: Stacking - Doppelblatterkennung nicht aktiviert",
        "Alarm/C stacking_camera not on / DE: Stacking - Kamera nicht on /GVL_C.Alm_CCD040",
        "A/ E Stacking_alignment camera is not in automatic operation/GVL_E.Alm_CCD043",
        "Warning/Prompt: C Stacking_Current Double Sheet Detection Not Enabled",
        "Alarm/C stacking_camera not on\n",
        "Alarm/C stacking_camera not on\r\n",
        "Alarm/C stacking_camera not on\r\n\r\n",
    ],
)
def test_ignore_reason_matches_real_texts_case_insensitive(tpl, text):
    assert tpl.ignore_reason(1, text) is not None
    assert tpl.ignore_spec.matches(1, text)


def test_ignore_matching_trims_only_trailing_line_breaks(tpl):
    assert tpl.ignore_reason(1, "camera not on \n") is not None  # the space still ends the match
    assert tpl.ignore_reason(1, "camera not on\nand more") is None
    assert tpl.ignore_reason(1, "camera not online\r\n") is None


@pytest.mark.parametrize(
    "text",
    [
        "Alarm/E-stacking_No.1 separator unwinding correction motor limit alarm",
        "Alarm/camera not online",
        "A/The negative belt 4 has exceeded the deviation correction range/GVL_",
    ],
)
def test_ignore_reason_leaves_real_alarms_alone(tpl, text):
    assert tpl.ignore_reason(51176, text) is None


def test_ignore_by_alert_number():
    tpl = StackerTemplate.model_validate(
        {
            "packml": {"running": [6], "stopped": [], "suspended": [], "suspended_modes": []},
            "alarm_ignore": [{"alert_number": 42, "reason": "x"}],
        }
    )
    assert tpl.ignore_reason(42, "any") == "x"
    assert tpl.ignore_reason(43, "any") is None
    assert tpl.ignore_spec == IgnoreSpec(patterns=(), numbers=(42,))


@pytest.mark.parametrize("matchers", [{"pattern": "x", "alert_number": 1}, {}])
def test_ignore_rule_needs_exactly_one_matcher(matchers):
    with pytest.raises(ValidationError):
        AlarmIgnoreRule(reason="r", **matchers)


@pytest.mark.parametrize("pattern", ["(?i)duplex", "a(?:b)", "("])
def test_ignore_pattern_rejects_inline_groups_and_bad_regex(pattern):
    with pytest.raises(ValidationError):
        AlarmIgnoreRule(pattern=pattern, reason="r")


def test_ignore_spec(tpl):
    assert len(tpl.ignore_spec.patterns) == 4
    assert tpl.ignore_spec.numbers == ()


@pytest.mark.parametrize(
    "tag",
    [
        "e_stacking_separator_tension",
        "anode_unwinding_tension",
        "cathode_main_traction_pipe_air_speed",
        "anode_traction_pressure",
    ],
)
def test_is_process_tag_accepts_real_process_tags(tpl, tag):
    assert tpl.is_process_tag(tag)


@pytest.mark.parametrize(
    "tag",
    [
        "machine_packml_state",
        "machine_packml_mode",
        "anode_cut_count",
        "anode_production_rate",
        "cathode_good_quantity",
        "anode_unwinding_a_remain_material",
        "cathode_unwinding_a_remain_material",
        "c_stacking_remain_separator_bottom",
        "d_stacking_remain_separator_top",
        "e_stacking_remain_separator_bottom",
        "e_stacking_remaining",
    ],
)
def test_is_process_tag_rejects_non_process_tags(tpl, tag):
    assert not tpl.is_process_tag(tag)


def test_yaml_anomaly_excludes_match_the_default_constant(tpl):
    assert tpl.anomaly.exclude_patterns == DEFAULT_ANOMALY_EXCLUDES


def test_defaults(tpl):
    assert (tpl.stop_min_s, tpl.incident_merge_s) == (30, 120)
    rule = tpl.anomaly_rule("x")
    assert rule is not None
    assert rule.zscore == ZScoreParams()
    assert rule.zscore.z == 4.0
    assert rule.ewma == EwmaParams()
    assert rule.threshold is None


def test_the_merge_window_must_end_before_the_late_alarm_window():
    """A group is forgotten once the stop detector has released its stops, at the end of the late
    alarm window; a merge window that long or longer would let a new stop join a forgotten one."""
    limit = int(LATE_ALARM_WINDOW.total_seconds())
    packml = {"running": [6], "stopped": [], "suspended": [], "suspended_modes": []}

    assert StackerTemplate.model_validate(
        {"packml": packml, "incident_merge_s": limit - 1}
    ).incident_merge_s == (limit - 1)
    for merge_s in (limit, limit + 1):
        with pytest.raises(ValidationError, match="incident_merge_s"):
            StackerTemplate.model_validate({"packml": packml, "incident_merge_s": merge_s})


def test_detector_params_have_a_std_floor(tpl):
    rule = tpl.anomaly_rule("x")
    assert rule is not None and rule.zscore is not None and rule.ewma is not None
    assert (rule.zscore.min_std, rule.ewma.min_std) == (0.01, 0.01)
    assert ZScoreParams(min_std=0).min_std == 0
    assert rule.ewma.rebaseline_s == 1800
    assert EwmaParams(rebaseline_s=60).rebaseline_s == 60
    assert EwmaParams(min_std=0.5).min_std == 0.5


def test_anomaly_rule_is_the_first_match():
    tpl = StackerTemplate.model_validate(
        {
            "packml": {"running": [6], "stopped": [], "suspended": [], "suspended_modes": []},
            "anomaly": {
                "exclude_patterns": [],
                "rules": [
                    {"tag_pattern": "^temp_", "zscore": None, "threshold": {"max": 80}},
                    {"tag_pattern": ".*"},
                ],
            },
        }
    )
    first = tpl.anomaly_rule("temp_motor")
    assert first is not None and first.zscore is None and first.threshold == ThresholdParams(max=80)
    assert tpl.anomaly_rule("other") == tpl.anomaly.rules[1]


def test_anomaly_rule_is_none_without_a_match():
    tpl = StackerTemplate.model_validate(
        {
            "packml": {"running": [6], "stopped": [], "suspended": [], "suspended_modes": []},
            "anomaly": {"exclude_patterns": [], "rules": [{"tag_pattern": "^temp_"}]},
        }
    )
    assert tpl.anomaly_rule("other") is None


def test_anomaly_patterns_must_compile():
    with pytest.raises(ValidationError):
        AnomalyConfig(exclude_patterns=["("], rules=[])
    with pytest.raises(ValidationError):
        AnomalyRule(tag_pattern="(")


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

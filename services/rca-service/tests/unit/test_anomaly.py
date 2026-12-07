import random

import pytest
from tests.fixtures.stacker_events import at, point

from rca.core.models import Anomaly, TagPoint, anomaly_id
from rca.core.template import (
    AnomalyConfig,
    AnomalyRule,
    EwmaParams,
    StackerTemplate,
    ThresholdParams,
    ZScoreParams,
)
from rca.detect.anomaly import AnomalyEngine, Ewma, RollingZScore, Threshold

TAG = "anode_tension"
TENSION = "e_stacking_separator_tension"


def engine_with(template: StackerTemplate, rule: AnomalyRule) -> AnomalyEngine:
    config = AnomalyConfig(exclude_patterns=template.anomaly.exclude_patterns, rules=[rule])
    return AnomalyEngine(template.model_copy(update={"anomaly": config}), stacker=7)


def zscore_only(template: StackerTemplate) -> AnomalyEngine:
    return engine_with(template, AnomalyRule(tag_pattern=".*", ewma=None))


def feed(
    engine: AnomalyEngine, tag: str, values: list[float], start: float = 0, running: bool = True
) -> list[Anomaly]:
    emitted: list[Anomaly] = []
    for i, value in enumerate(values):
        emitted += engine.observe(point(tag, value, at(start + i)), running, "replay")
    return emitted


def noise(n: int, seed: int = 1, mean: float = 10.0, sigma: float = 0.1) -> list[float]:
    rng = random.Random(seed)
    return [rng.gauss(mean, sigma) for _ in range(n)]


def test_constant_signal_never_flags(template: StackerTemplate):
    zscore, ewma = RollingZScore(ZScoreParams()), Ewma(EwmaParams())
    for i in range(500):
        for detector in (zscore, ewma):
            score = detector.observe(at(i), 0.0)
            assert score is None or not score.flagged
    assert feed(AnomalyEngine(template, stacker=7), TAG, [0.0] * 500) == []


def test_zscore_needs_60_samples_and_3_consecutive(template: StackerTemplate):
    engine = zscore_only(template)
    assert feed(engine, TAG, noise(60)) == []
    assert feed(engine, TAG, [20.0, 20.0], start=60) == []
    (anomaly,) = feed(engine, TAG, [20.0], start=62)
    assert anomaly.detector == "zscore"
    assert anomaly.direction == "high"
    assert anomaly.started_at == at(60)
    assert anomaly.ended_at is None
    assert anomaly.stacker == 7
    assert anomaly.tag == TAG
    assert anomaly.source == "replay"
    assert anomaly.id == anomaly_id(7, TAG, "zscore", at(60))


def test_zscore_flags_low_values(template: StackerTemplate):
    engine = zscore_only(template)
    feed(engine, TAG, noise(60))
    (anomaly,) = feed(engine, TAG, [0.0] * 3, start=60)
    assert anomaly.direction == "low"
    assert anomaly.peak == 0.0


def test_zscore_below_min_samples_is_undefined():
    detector = RollingZScore(ZScoreParams())
    scores = [detector.observe(at(i), v) for i, v in enumerate(noise(59))]
    assert scores == [None] * 59
    assert detector.observe(at(59), 50.0) is None
    assert detector.observe(at(60), 50.0) is not None


def test_zscore_window_forgets_old_samples():
    values = noise(60)
    recent, stale = RollingZScore(ZScoreParams()), RollingZScore(ZScoreParams())
    for i, v in enumerate(values):
        recent.observe(at(i), v)
        stale.observe(at(i), v)
    assert recent.observe(at(100), 50.0) is not None
    # 31 min later every sample is older than the 30-min window
    assert stale.observe(at(31 * 60 + 59), 50.0) is None
    assert stale.observe(at(31 * 60 + 60), 50.0) is None


def test_zscore_keeps_only_the_window():
    detector = RollingZScore(ZScoreParams(window_s=100))
    for i in range(1000):
        detector.observe(at(i), float(i % 7))
    assert len(detector._values) == len(detector._times) <= 101


def test_zscore_window_edge_is_inclusive():
    def primed() -> RollingZScore:
        detector = RollingZScore(ZScoreParams(window_s=10, min_samples=3))
        for i, v in enumerate([1.0, 2.0, 3.0]):
            detector.observe(at(i), v)
        return detector

    assert primed().observe(at(10), 3.0) is not None  # t=0 is exactly 10 s old: still in
    assert primed().observe(at(10.001), 3.0) is None  # t=0 fell out, 2 samples left


def test_ewma_flags_drift(template: StackerTemplate):
    engine = engine_with(template, AnomalyRule(tag_pattern=".*", zscore=None))
    assert feed(engine, TAG, noise(100)) == []
    ramp = [10.0 + 0.5 * i for i in range(1, 60)]
    emitted = feed(engine, TAG, ramp, start=100)
    assert emitted
    anomaly = emitted[0]
    assert anomaly.detector == "ewma"
    assert anomaly.direction == "high"
    assert anomaly.ended_at is None
    assert anomaly.score > 4.0


def test_ewma_update_rule():
    detector = Ewma(EwmaParams(alpha=0.5, min_samples=2, sigma=1.0, consecutive=1))
    assert detector.observe(at(0), 0.0) is None  # mean = 0, var = 0
    assert detector.observe(at(1), 2.0) is None  # var still 0 -> undefined; mean = 1, var = 1.0
    score = detector.observe(at(2), 4.0)  # |4 - 1| / sqrt(1) = 3
    assert score is not None
    assert score.score == pytest.approx(3.0)
    assert score.flagged
    assert score.direction == "high"


def test_anomaly_ends_at_first_sample_back_inside(template: StackerTemplate):
    engine = engine_with(
        template,
        AnomalyRule(tag_pattern=".*", zscore=None, ewma=None, threshold=ThresholdParams(max=5)),
    )
    (opened,) = feed(engine, TAG, [1.0, 6.0])
    assert opened.started_at == at(1)
    assert opened.ended_at is None
    assert feed(engine, TAG, [8.0, 7.0], start=2) == []
    (closed,) = feed(engine, TAG, [4.0, 9.0], start=4)[:1]
    assert closed.id == opened.id
    assert closed.ended_at == at(4)
    assert closed.peak == 8.0
    assert closed.score == pytest.approx(3.0)
    # the next violation is a new anomaly
    assert feed(engine, TAG, [1.0], start=6)[0].started_at == at(5)


def test_threshold_rule(template: StackerTemplate):
    rule = AnomalyRule.model_validate(
        {"tag_pattern": "^e_stacking_separator_tension$", "threshold": {"max": 5}}
    )
    engine = engine_with(template, rule.model_copy(update={"zscore": None, "ewma": None}))
    assert feed(engine, TENSION, [4.0, 5.0]) == []
    (anomaly,) = feed(engine, TENSION, [7.5], start=2)
    assert anomaly.detector == "threshold"
    assert anomaly.direction == "high"
    assert anomaly.score == pytest.approx(2.5)
    assert anomaly.started_at == at(2)


def test_threshold_min_and_both_limits():
    detector = Threshold(ThresholdParams(min=1.0, max=5.0))
    assert detector.consecutive == 1
    low = detector.observe(at(0), -2.0)
    assert (low.flagged, low.score, low.direction) == (True, 3.0, "low")
    assert detector.observe(at(1), 1.0).flagged is False
    assert detector.observe(at(2), 5.0).flagged is False
    assert Threshold(ThresholdParams()).observe(at(0), 1e9).flagged is False


def test_detectors_of_one_tag_run_independently(template: StackerTemplate):
    engine = AnomalyEngine(template, stacker=7)
    feed(engine, TAG, noise(100))
    ramp = [10.0 + 0.5 * i for i in range(1, 12)]
    emitted = feed(engine, TAG, ramp, start=100)
    assert {a.detector for a in emitted} == {"zscore", "ewma"}
    assert len({a.id for a in emitted}) == 2


def test_engine_ignores_non_process_and_not_running(template: StackerTemplate):
    engine = AnomalyEngine(template, stacker=7)
    for tag in ("machine_packml_state", "anode_cut_count", "m_stacking_production_rate"):
        assert feed(engine, tag, noise(60) + [99.0] * 5) == []
    assert feed(engine, TAG, noise(60)) == []
    assert feed(engine, TAG, [99.0] * 5, start=60, running=False) == []
    assert all(tag == TAG for _, tag in engine._runs)
    assert len(engine._runs) == 1


def test_engine_skips_unusable_values(template: StackerTemplate):
    engine = zscore_only(template)
    feed(engine, TAG, noise(60))
    values: list[float | str | bool] = [float("nan"), float("inf"), True, "99", -float("inf")]
    points = [point(TAG, v, at(60 + i)) for i, v in enumerate(values)]
    bad = TagPoint.model_validate({**point(TAG, 99.0, at(70)).model_dump(), "quality": "bad"})
    for p in [*points, bad, bad, bad]:
        assert engine.observe(p, True, "replay") == []
    assert feed(engine, TAG, [99.0] * 2, start=80) == []
    assert len(feed(engine, TAG, [99.0], start=82)) == 1


def test_engine_tag_without_rule_is_skipped(template: StackerTemplate):
    config = AnomalyConfig(
        exclude_patterns=[], rules=[AnomalyRule(tag_pattern="^only_this$", ewma=None)]
    )
    engine = AnomalyEngine(template.model_copy(update={"anomaly": config}), stacker=7)
    assert feed(engine, TAG, noise(60) + [99.0] * 5) == []


def test_non_running_samples_do_not_feed_detectors(template: StackerTemplate):
    engine = zscore_only(template)
    feed(engine, TAG, noise(59))
    feed(engine, TAG, [99.0] * 10, start=59, running=False)
    assert feed(engine, TAG, [99.0] * 3, start=70) == []  # window still has only 59 samples


def test_stop_running_closes_open_anomaly(template: StackerTemplate):
    engine = zscore_only(template)
    feed(engine, TAG, noise(60))
    (opened,) = feed(engine, TAG, [20.0] * 3, start=60)
    (closed,) = engine.stop_running(at(65))
    assert closed.id == opened.id
    assert closed.ended_at == at(65)
    assert closed.peak == 20.0
    assert engine.stop_running(at(66)) == []


def test_stop_running_drops_a_streak_that_never_opened(template: StackerTemplate):
    engine = zscore_only(template)
    feed(engine, TAG, noise(60))
    assert feed(engine, TAG, [20.0] * 2, start=60) == []
    assert engine.stop_running(at(62)) == []
    # the streak starts over after the stop
    assert feed(engine, TAG, [20.0] * 2, start=100) == []


def test_streak_interrupted_before_consecutive_never_opens(template: StackerTemplate):
    engine = zscore_only(template)
    feed(engine, TAG, noise(60))
    assert feed(engine, TAG, [20.0, 20.0, 10.0], start=60) == []
    assert feed(engine, TAG, [10.0] * 3, start=63) == []


def test_results_depend_only_on_the_points(template: StackerTemplate):
    values = noise(80, seed=3) + [20.0] * 4 + noise(10, seed=4)

    def run() -> list[Anomaly]:
        engine = AnomalyEngine(template, stacker=7)
        return feed(engine, TAG, values)

    first, second = run(), run()
    assert first and first == second

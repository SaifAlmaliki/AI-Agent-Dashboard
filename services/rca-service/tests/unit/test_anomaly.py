import random
from datetime import datetime

import pytest
from tests.fixtures.stacker_events import at, point

from rca.core.models import Anomaly, DetectorName, TagPoint, anomaly_id
from rca.core.template import (
    AnomalyConfig,
    AnomalyRule,
    EwmaParams,
    StackerTemplate,
    ThresholdParams,
    ZScoreParams,
)
from rca.detect.anomaly import AnomalyEngine, Ewma, RollingZScore, Score, Threshold, _Run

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
    def primed(n: int) -> RollingZScore:
        detector = RollingZScore(ZScoreParams())
        for i, v in enumerate(noise(n)):
            detector.observe(at(i), v)
        return detector

    assert primed(60).observe(at(100), 50.0) is not None
    # 31 min later every sample is older than the 30-min window
    assert primed(60).observe(at(31 * 60 + 60), 50.0) is None
    # 100 samples seen, only 50 (t = 50..99) still inside the window -> below min_samples
    assert primed(100).observe(at(1800 + 50), 50.0) is None
    # 61 still inside (t = 39..99)
    assert primed(100).observe(at(1800 + 39), 50.0) is not None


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


def ewma_only(template: StackerTemplate) -> AnomalyEngine:
    return engine_with(template, AnomalyRule(tag_pattern=".*", zscore=None))


def test_ewma_flags_fast_ramp(template: StackerTemplate):
    engine = ewma_only(template)
    assert feed(engine, TAG, noise(100)) == []
    ramp = [10.0 + 0.5 * i for i in range(1, 60)]
    (anomaly,) = feed(engine, TAG, ramp, start=100)
    assert anomaly.detector == "ewma"
    assert anomaly.direction == "high"
    assert anomaly.ended_at is None
    assert anomaly.score > 4.0


def test_ewma_flags_level_shift(template: StackerTemplate):
    engine = ewma_only(template)
    assert feed(engine, TAG, noise(100)) == []  # 10 sigma step, held for 10 samples
    (opened,) = feed(engine, TAG, [11.0] * 10, start=100)
    assert opened.detector == "ewma"
    assert opened.direction == "high"
    assert opened.started_at == at(100)
    assert opened.ended_at is None
    assert opened.peak == 11.0
    assert opened.score > 8.0
    (closed,) = feed(engine, TAG, noise(5, seed=2), start=110)
    assert closed.id == opened.id
    assert closed.ended_at == at(110)


def test_ewma_slow_ramp_is_not_detected(template: StackerTemplate):
    # Known limit (engineer review): the EWMA follows a drift of 0.05 sigma/sample, so it never
    # leaves the band. 400 samples = 20 sigma in total.
    engine = ewma_only(template)
    assert feed(engine, TAG, noise(100)) == []
    ramp = [10.0 + 0.005 * i for i in range(1, 401)]
    assert feed(engine, TAG, ramp, start=100) == []


def test_ewma_baseline_is_frozen_while_flagged():
    detector = Ewma(EwmaParams(alpha=0.5, min_samples=2, sigma=1.0, consecutive=1, min_std=0.0))
    detector.observe(at(0), 0.0)
    detector.observe(at(1), 2.0)  # mean = 1, var = 1
    first = detector.observe(at(2), 4.0)
    assert first is not None and first.flagged
    again = detector.observe(at(3), 4.0)
    assert again is not None
    assert again.score == pytest.approx(first.score)  # baseline untouched by the flagged sample
    inside = detector.observe(at(4), 1.5)
    assert inside is not None and not inside.flagged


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
    closed, reopened = feed(engine, TAG, [4.0, 9.0], start=4)
    assert closed.id == opened.id
    assert closed.ended_at == at(4)
    assert closed.peak == 8.0
    assert closed.score == pytest.approx(3.0)
    # the next violation is a new anomaly, closed by the following sample inside
    assert reopened.id != opened.id
    assert reopened.started_at == at(5)
    assert reopened.ended_at is None
    (reclosed,) = feed(engine, TAG, [1.0], start=6)
    assert reclosed.id == reopened.id
    assert reclosed.started_at == at(5)
    assert reclosed.ended_at == at(6)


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


FLAGGED = Score(True, 9.0, "high")
INSIDE = Score(False, 0.5, "high")


class Scripted:
    name: DetectorName = "zscore"
    consecutive = 3

    def __init__(self, scores: list[Score | None]) -> None:
        self._scores = iter(scores)

    def observe(self, ts: datetime, value: float) -> Score | None:
        return next(self._scores)


def test_undefined_score_resets_a_pending_streak_only():
    run = _Run(Scripted([FLAGGED, FLAGGED, None, FLAGGED, FLAGGED, FLAGGED]), 7, "a", TAG)
    emitted = [run.feed(at(i), 1.0, "live") for i in range(6)]
    assert emitted[:5] == [None] * 5
    opened = emitted[5]
    assert opened is not None
    assert opened.started_at == at(3)


def test_undefined_score_never_closes_an_open_anomaly(template: StackerTemplate):
    rule = AnomalyRule(tag_pattern=".*", ewma=None, zscore=ZScoreParams(window_s=100))
    engine = engine_with(template, rule)
    assert feed(engine, TAG, noise(60)) == []
    (opened,) = feed(engine, TAG, [20.0] * 3, start=60)
    # the gap empties the window: every score is undefined until 60 samples are back inside
    assert feed(engine, TAG, noise(60, seed=5), start=200) == []
    (closed,) = feed(engine, TAG, [10.0], start=260)
    assert closed.id == opened.id
    assert closed.ended_at == at(260)
    assert closed.peak == 20.0


def test_duplicate_sample_is_not_counted_twice(template: StackerTemplate):
    engine = zscore_only(template)
    feed(engine, TAG, noise(60))
    assert feed(engine, TAG, [20.0, 20.0], start=60) == []
    assert engine.observe(point(TAG, 20.0, at(61)), True, "replay") == []
    assert engine.skipped == 1
    (opened,) = feed(engine, TAG, [20.0], start=62)
    assert opened.started_at == at(60)


def test_late_sample_is_ignored_and_never_closes_before_it_started(template: StackerTemplate):
    engine = zscore_only(template)
    feed(engine, TAG, noise(60))
    (opened,) = feed(engine, TAG, [20.0] * 3, start=60)
    assert engine.observe(point(TAG, 10.0, at(30)), True, "replay") == []
    assert engine.skipped == 1
    (closed,) = feed(engine, TAG, [10.0], start=63)
    assert closed.id == opened.id
    assert closed.ended_at == at(63)
    assert closed.ended_at >= closed.started_at


def test_timestamp_order_is_tracked_per_tag(template: StackerTemplate):
    engine = AnomalyEngine(template, stacker=7)
    feed(engine, TAG, [1.0] * 5, start=10)
    feed(engine, "cathode_tension", [1.0] * 5, start=0)
    assert engine.skipped == 0


def test_zscore_effective_std_has_a_floor():
    detector = RollingZScore(ZScoreParams(min_samples=3, min_std=0.5))
    for i in range(3):
        detector.observe(at(i), 0.0)
    score = detector.observe(at(3), 1.0)
    assert score is not None
    assert score.score == pytest.approx(2.0)  # 1 / max(0, 0.5)


def test_without_a_floor_a_constant_window_is_undefined():
    zscore = RollingZScore(ZScoreParams(min_samples=3, min_std=0.0))
    ewma = Ewma(EwmaParams(min_samples=2, min_std=0.0))
    for i in range(5):
        zscore.observe(at(i), 1.0)
        ewma.observe(at(i), 1.0)
    assert zscore.observe(at(5), 2.0) is None
    assert ewma.observe(at(5), 2.0) is None


def test_ewma_effective_std_has_a_floor():
    detector = Ewma(EwmaParams(alpha=0.5, min_samples=2, min_std=0.5))
    detector.observe(at(0), 0.0)
    detector.observe(at(1), 0.0)
    score = detector.observe(at(2), 1.0)
    assert score is not None
    assert score.score == pytest.approx(2.0)


def test_quantised_signal_never_flags(template: StackerTemplate):
    engine = AnomalyEngine(template, stacker=7)
    assert feed(engine, TAG, [3.12 + 0.01 * (i % 2) for i in range(200)]) == []
    # a single quantisation step of a flat signal, held
    assert feed(engine, "cathode_tension", [3.12] * 100 + [3.13] * 10) == []
    assert feed(engine, "separator_tension", [0.0] * 200) == []


def test_ten_sigma_step_of_a_noisy_signal_is_still_flagged(template: StackerTemplate):
    engine = AnomalyEngine(template, stacker=7)
    assert feed(engine, TAG, noise(100)) == []
    emitted = feed(engine, TAG, [11.0] * 3, start=100)
    assert {a.detector for a in emitted} == {"zscore", "ewma"}


def test_ewma_rebaselines_after_a_held_level_shift(template: StackerTemplate):
    engine = ewma_only(template)
    assert feed(engine, TAG, noise(100)) == []
    held = noise(2400, seed=7, mean=11.0)  # 10 sigma step, held for 40 min
    (opened,) = feed(engine, TAG, held[:3], start=100)
    assert opened.started_at == at(100)
    assert feed(engine, TAG, held[3:1800], start=103) == []
    (closed,) = feed(engine, TAG, held[1800:1801], start=1900)
    assert closed.id == opened.id
    assert closed.ended_at == at(1900)  # first flagged sample + rebaseline_s
    assert closed.ended_at >= closed.started_at
    # re-seeded at the new level: warm-up, then inside the band; no repeat anomaly
    assert feed(engine, TAG, held[1801:], start=1901) == []


def test_ewma_does_not_repeat_after_a_stop_at_the_shifted_level(template: StackerTemplate):
    engine = ewma_only(template)
    feed(engine, TAG, noise(100))
    emitted = feed(engine, TAG, noise(2400, seed=7, mean=11.0), start=100)
    assert [a.ended_at is None for a in emitted] == [True, False]
    assert engine.stop_running(at(2500)) == []
    assert feed(engine, TAG, noise(300, seed=8, mean=11.0), start=3000) == []


def test_ewma_rebaseline_reseeds_the_detector():
    params = EwmaParams(
        alpha=0.5, min_samples=2, sigma=1.0, consecutive=1, min_std=0.5, rebaseline_s=10
    )
    detector = Ewma(params)
    detector.observe(at(0), 0.0)
    detector.observe(at(1), 2.0)  # mean = 1, var = 1
    flagged = detector.observe(at(2), 4.0)
    assert flagged is not None and flagged.flagged
    still = detector.observe(at(11), 4.0)
    assert still is not None and still.flagged  # 9 s into the flagged run
    cut = detector.observe(at(12), 4.0)  # 10 s into the flagged run: re-baseline
    assert cut is not None and not cut.flagged
    assert cut.score == pytest.approx(flagged.score)
    assert detector.observe(at(13), 4.1) is None  # warming up again from mean = 4.0
    inside = detector.observe(at(14), 4.2)
    assert inside is not None and not inside.flagged


def test_stop_running_never_ends_before_the_start(template: StackerTemplate):
    engine = zscore_only(template)
    feed(engine, TAG, noise(60))
    (opened,) = feed(engine, TAG, [20.0] * 3, start=60)
    (closed,) = engine.stop_running(at(30))
    assert closed.id == opened.id
    assert closed.ended_at == opened.started_at

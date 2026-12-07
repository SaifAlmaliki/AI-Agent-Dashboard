"""Anomaly detectors: rolling z-score (spikes), EWMA (level shifts), threshold (hard limits).

The EWMA is a level-shift detector. Slow drift is a known gap: the mean follows it and the
variance absorbs it (engineer review list).
"""

import math
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol

from rca.core.models import Anomaly, DerivedSource, DetectorName, TagPoint, anomaly_id
from rca.core.template import (
    AnomalyRule,
    EwmaParams,
    StackerTemplate,
    ThresholdParams,
    ZScoreParams,
)

Direction = Literal["high", "low"]
MIN_STD = 1e-9


@dataclass(frozen=True)
class Score:
    flagged: bool
    score: float
    direction: Direction


class Detector(Protocol):
    """Pure function of the (timestamp, value) sequence fed in; `None` while it cannot judge."""

    name: DetectorName
    consecutive: int

    def observe(self, ts: datetime, value: float) -> Score | None: ...


def _direction(delta: float) -> Direction:
    return "high" if delta >= 0 else "low"


class RollingZScore:
    """Z-score against the samples of the last `window_s` seconds, before the new sample joins."""

    name: DetectorName = "zscore"

    def __init__(self, params: ZScoreParams) -> None:
        self._params = params
        self.consecutive = params.consecutive
        self._window = timedelta(seconds=params.window_s)
        self._times: deque[datetime] = deque()
        self._values: deque[float] = deque()

    def observe(self, ts: datetime, value: float) -> Score | None:
        cutoff = ts - self._window
        while self._times and self._times[0] < cutoff:
            self._times.popleft()
            self._values.popleft()
        score = self._score(value)
        self._times.append(ts)
        self._values.append(value)
        return score

    def _score(self, value: float) -> Score | None:
        n = len(self._values)
        if n < self._params.min_samples or n == 0:
            return None
        mean = sum(self._values) / n
        std = max(math.sqrt(sum((x - mean) ** 2 for x in self._values) / n), self._params.min_std)
        if std < MIN_STD:
            return None
        z = (value - mean) / std
        return Score(abs(z) >= self._params.z, abs(z), _direction(z))


class Ewma:
    """Level-shift detector: distance from an exponentially weighted mean, in weighted deviations.

    The baseline (mean, variance) is frozen while a sample is flagged, so a step stays flagged until
    the signal is back inside the band. A level that stays changed is a new normal: once samples
    have been flagged for `rebaseline_s` of data time in a row, that sample is reported as not
    flagged (which closes the anomaly there) and the detector re-seeds from its value and warms up
    again. Known gap (engineer review list): a slow drift is followed by the mean and absorbed by
    the variance, so it is never flagged.
    """

    name: DetectorName = "ewma"

    def __init__(self, params: EwmaParams) -> None:
        self._params = params
        self.consecutive = params.consecutive
        self._mean = 0.0
        self._var = 0.0
        self._seen = 0
        self._flagged_since: datetime | None = None
        self._rebaseline = timedelta(seconds=params.rebaseline_s)

    def observe(self, ts: datetime, value: float) -> Score | None:
        if self._seen == 0:
            self._seed(value)
            return None
        diff = value - self._mean
        score = self._score(diff)
        if score is not None and score.flagged:
            if self._flagged_since is None:
                self._flagged_since = ts
            if ts - self._flagged_since < self._rebaseline:
                return score
            self._seed(value)
            return Score(False, score.score, score.direction)
        self._flagged_since = None
        alpha = self._params.alpha
        self._mean += alpha * diff
        self._var = (1 - alpha) * (self._var + alpha * diff * diff)
        self._seen += 1
        return score

    def _seed(self, value: float) -> None:
        self._mean = value
        self._var = 0.0
        self._seen = 1
        self._flagged_since = None

    def _score(self, diff: float) -> Score | None:
        if self._seen < self._params.min_samples:
            return None
        std = max(math.sqrt(self._var), self._params.min_std)
        if std < MIN_STD:
            return None
        sigmas = abs(diff) / std
        return Score(sigmas > self._params.sigma, sigmas, _direction(diff))


class Threshold:
    """Flagged while the value is outside `[min, max]`; the score is the distance to the limit."""

    name: DetectorName = "threshold"
    consecutive = 1

    def __init__(self, params: ThresholdParams) -> None:
        self._params = params

    def observe(self, ts: datetime, value: float) -> Score | None:
        low, high = self._params.min, self._params.max
        if high is not None and value > high:
            return Score(True, value - high, "high")
        if low is not None and value < low:
            return Score(True, low - value, "low")
        return Score(False, 0.0, "high")


def build_detectors(rule: AnomalyRule) -> list[Detector]:
    detectors: list[Detector] = []
    if rule.zscore is not None:
        detectors.append(RollingZScore(rule.zscore))
    if rule.ewma is not None:
        detectors.append(Ewma(rule.ewma))
    if rule.threshold is not None:
        detectors.append(Threshold(rule.threshold))
    return detectors


class _Run:
    """One detector's streak and open-anomaly bookkeeping for one tag."""

    def __init__(self, detector: Detector, stacker: int, asset_path: str, tag: str) -> None:
        self._detector = detector
        self._stacker = stacker
        self._asset_path = asset_path
        self._tag = tag
        self._streak = 0
        self._started_at: datetime | None = None
        self._best: Score | None = None
        self._peak = 0.0
        self._source: DerivedSource = "live"
        self._open = False

    def feed(self, ts: datetime, value: float, source: DerivedSource) -> Anomaly | None:
        score = self._detector.observe(ts, value)
        if score is None:
            if not self._open:
                self._reset()
            return None
        if not score.flagged:
            return self.close(ts)
        if self._streak == 0:
            self._started_at = ts
        self._streak += 1
        if self._best is None or score.score > self._best.score:
            self._best, self._peak = score, value
        if self._open or self._streak < self._detector.consecutive:
            return None
        self._open, self._source = True, source
        return self._anomaly(None)

    def close(self, at: datetime) -> Anomaly | None:
        anomaly = self._anomaly(self._ended_at(at)) if self._open else None
        self._reset()
        return anomaly

    def _ended_at(self, at: datetime) -> datetime:
        # guard: a close reported before the anomaly's start never ends it before it started
        return max(at, self._started_at) if self._started_at is not None else at

    def _reset(self) -> None:
        self._streak = 0
        self._started_at = None
        self._best = None
        self._open = False

    def _anomaly(self, ended_at: datetime | None) -> Anomaly:
        if self._started_at is None or self._best is None:
            raise RuntimeError("anomaly requested before any sample was flagged")
        name = self._detector.name
        return Anomaly(
            id=anomaly_id(self._stacker, self._tag, name, self._started_at),
            stacker=self._stacker,
            asset_path=self._asset_path,
            tag=self._tag,
            detector=name,
            started_at=self._started_at,
            ended_at=ended_at,
            peak=self._peak,
            score=self._best.score,
            direction=self._best.direction,
            source=self._source,
        )


class AnomalyEngine:
    """Runs every configured detector of every numeric process tag of one stacker.

    Only samples taken while the stacker is running count. An anomaly opens (and is emitted with
    `ended_at=None`) at the first of `consecutive` flagged samples and is emitted again, closed,
    at the first defined sample that is not flagged, or when the stacker stops running. An
    undefined score (detector still warming up) neither closes nor changes an open anomaly.

    Per (asset, tag) the samples must arrive in strictly increasing time: a sample at or before the
    last one fed is skipped and counted in `skipped`.
    """

    def __init__(self, template: StackerTemplate, stacker: int) -> None:
        self._template = template
        self._stacker = stacker
        self._runs: dict[tuple[str, str], list[_Run]] = {}
        self._last_ts: dict[tuple[str, str], datetime] = {}
        self.skipped = 0

    def observe(self, point: TagPoint, running: bool, source: DerivedSource) -> list[Anomaly]:
        value = point.value
        if (
            not running
            or point.quality == "bad"
            or isinstance(value, bool)
            or not isinstance(value, int | float)
            or not math.isfinite(value)
            or not self._template.is_process_tag(point.tag)
        ):
            return []
        runs = self._runs_for(point)
        if not runs:
            return []
        key = (point.asset_path, point.tag)
        last = self._last_ts.get(key)
        if last is not None and point.timestamp <= last:
            self.skipped += 1
            return []
        self._last_ts[key] = point.timestamp
        results = (run.feed(point.timestamp, float(value), source) for run in runs)
        return [anomaly for anomaly in results if anomaly is not None]

    def stop_running(self, at: datetime) -> list[Anomaly]:
        results = (run.close(at) for runs in self._runs.values() for run in runs)
        return [anomaly for anomaly in results if anomaly is not None]

    def _runs_for(self, point: TagPoint) -> list[_Run]:
        key = (point.asset_path, point.tag)
        runs = self._runs.get(key)
        if runs is None:
            rule = self._template.anomaly_rule(point.tag)
            detectors = build_detectors(rule) if rule is not None else []
            runs = [_Run(d, self._stacker, point.asset_path, point.tag) for d in detectors]
            self._runs[key] = runs
        return runs

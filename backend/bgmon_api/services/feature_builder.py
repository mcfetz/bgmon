"""Feature engineering for BG prediction v2.

Builds tabular features from GlucoseReading, LogEntry, BasalRateHistory,
GlobalSettings, and time-of-day signals for a forecast target horizon.

v2 replaces the patient-constant settings columns (basal rate, action hours,
correction factor — zero variance within one patient) and the raw 2h/4h sums
with time-aware treatment features: exponentially decaying active carbs,
linearly decaying active insulin, recent 30-minute sums and minutes since the
last carb/insulin entry.  The BG block gains a slope-change (acceleration)
term.

The module uses deterministic window-based aggregation. It never touches the
database directly — callers pass in-memory model instances.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bgmon_api.models import (
        BasalRateHistory,
        GlobalSettings,
        GlucoseReading,
        LogEntry,
    )

# ── error types ────────────────────────────────────────────────────────


class InsufficientContextError(RuntimeError):
    """Raised when build_features() cannot produce a feature vector.

    Callers should catch this and return a controlled unavailable payload
    rather than propagating the exception to the HTTP layer.
    """

    def __init__(self, reason: str, context: FeatureContext) -> None:
        super().__init__(reason)
        self.reason: str = reason
        self.context: FeatureContext = context


# ── data classes ───────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class FeatureContext:
    """Immutable snapshot of all inputs needed to build a feature vector."""

    glucose_readings: list[GlucoseReading]
    log_entries: list[LogEntry]
    basal_rate: BasalRateHistory | None
    global_settings: GlobalSettings | None
    reference_time: datetime
    # Mean grams of carbs logged in each UTC hour-of-day per day (24 values),
    # learned at training time and shipped in the model manifest.  Optional:
    # without it the expected-carb features are 0.
    carbs_hourly_profile: tuple[float, ...] | None = None

    def __post_init__(self) -> None:
        """Attach UTC timezone to naive reference_time."""
        if self.reference_time.tzinfo is None:
            object.__setattr__(
                self, "reference_time", self.reference_time.replace(tzinfo=UTC)
            )


@dataclass(frozen=True, slots=True)
class FeatureMatrix:
    """Tabular feature matrix and aligned target column (if targets provided)."""

    features: list[list[float]] = field(default_factory=list)
    feature_names: list[str] = field(default_factory=list)
    target_sgv: list[float | None] = field(default_factory=list)


_FEATURE_NAMES: tuple[str, ...] = (
    "latest_bg",
    "bg_mean_30m",
    "bg_mean_60m",
    "bg_mean_120m",
    "bg_slope_30m_per_min",
    "bg_slope_60m_per_min",
    "bg_slope_change_per_min",
    "carbs_active",
    "carbs_recent_30m",
    "minutes_since_last_carb",
    "carbs_expected_4h",
    "carbs_deficit_4h",
    "carbs_expected_next_2h",
    "insulin_active",
    "insulin_recent_30m",
    "minutes_since_last_insulin",
    "hour_sin",
    "hour_cos",
)


def feature_names() -> list[str]:
    """Return ordered canonical feature names."""
    return list(_FEATURE_NAMES)


@dataclass(frozen=True, slots=True)
class _FeatureRow:
    """Single-row decomposed feature values.

    Use .to_feature_vector() or .to_feature_matrix() to get the ordered
    float list guaranteed to match feature_names() order.
    """

    latest_bg: float
    bg_mean_30m: float
    bg_mean_60m: float
    bg_mean_120m: float
    bg_slope_30m_per_min: float
    bg_slope_60m_per_min: float
    bg_slope_change_per_min: float
    carbs_active: float
    carbs_recent_30m: float
    minutes_since_last_carb: float
    carbs_expected_4h: float
    carbs_deficit_4h: float
    carbs_expected_next_2h: float
    insulin_active: float
    insulin_recent_30m: float
    minutes_since_last_insulin: float
    hour_sin: float
    hour_cos: float

    def to_feature_vector(self) -> list[float]:
        """Return ordered float list matching feature_names() order."""
        return [
            self.latest_bg,
            self.bg_mean_30m,
            self.bg_mean_60m,
            self.bg_mean_120m,
            self.bg_slope_30m_per_min,
            self.bg_slope_60m_per_min,
            self.bg_slope_change_per_min,
            self.carbs_active,
            self.carbs_recent_30m,
            self.minutes_since_last_carb,
            self.carbs_expected_4h,
            self.carbs_deficit_4h,
            self.carbs_expected_next_2h,
            self.insulin_active,
            self.insulin_recent_30m,
            self.minutes_since_last_insulin,
            self.hour_sin,
            self.hour_cos,
        ]

    def to_feature_matrix(self) -> list[list[float]]:
        """Return matrix form (single row for single-sample use)."""
        return [self.to_feature_vector()]


# ── builder ────────────────────────────────────────────────────────────


class FeatureBuilder:
    """Build feature vectors from glucose and treatment history context.

    Usage::

        ctx = FeatureContext(
            glucose_readings=bg_list,
            log_entries=log_list,
            basal_rate=basal,
            global_settings=settings,
            reference_time=datetime.now(UTC),
        )
        try:
            features = FeatureBuilder().build_features(ctx)
            vec = features.to_feature_vector()
        except InsufficientContextError as e:
            # Return controlled unavailable payload
            ...
    """

    # Minimum number of BG readings required
    _MIN_BG_COUNT: int = 2

    # Max age of the most recent BG reading (seconds) before declaring stale
    _MAX_BG_AGE_S: int = 1800  # 30 minutes

    # Look-back windows for feature aggregation
    _WINDOW_30M: timedelta = timedelta(minutes=30)
    _WINDOW_60M: timedelta = timedelta(minutes=60)
    _WINDOW_120M: timedelta = timedelta(hours=2)

    # Treatment feature parameters
    _CARB_DECAY_TAU_MIN: float = 60.0  # exponential decay constant
    _RECENT_WINDOW_MIN: float = 30.0
    _MAX_MINUTES_SINCE: float = 240.0  # cap = log look-back (4h)
    _DEFAULT_INSULIN_ACTION_HOURS: float = 4.0

    # ── public API ──────────────────────────────────────────────────

    def build_features(
        self,
        context: FeatureContext,
        *,
        horizon_minutes: int | None = None,  # noqa: ARG002 — v2 uses shared features
    ) -> _FeatureRow:
        """Build a single feature row from the given context.

        *horizon_minutes* is accepted for call-site compatibility but has no
        effect on the feature values in v2 (same features for all horizons).
        """
        self._validate_context(context)

        bg_values, bg_timestamps = self._extract_bg_series(context)
        ref_time = context.reference_time

        slope_30 = self._slope_in_window(
            bg_values, bg_timestamps, ref_time, self._WINDOW_30M
        )
        slope_60 = self._slope_in_window(
            bg_values, bg_timestamps, ref_time, self._WINDOW_60M
        )

        carbs = self._treatment_entries(
            context.log_entries, "carbs", ref_time, self._MAX_MINUTES_SINCE
        )
        insulin_action_min = self._insulin_action_hours(context) * 60.0
        insulin = self._treatment_entries(
            context.log_entries, "insulin", ref_time, insulin_action_min
        )

        profile = context.carbs_hourly_profile
        carbs_expected_4h = self._expected_carbs(profile, ref_time, -240.0, 0.0)
        carbs_actual_4h = sum(value for _, value in carbs)
        carbs_expected_next_2h = self._expected_carbs(profile, ref_time, 0.0, 120.0)

        kwargs: dict[str, float] = {
            "latest_bg": bg_values[-1],
            "bg_mean_30m": self._mean_in_window(
                bg_values, bg_timestamps, ref_time, self._WINDOW_30M
            ),
            "bg_mean_60m": self._mean_in_window(
                bg_values, bg_timestamps, ref_time, self._WINDOW_60M
            ),
            "bg_mean_120m": self._mean_in_window(
                bg_values, bg_timestamps, ref_time, self._WINDOW_120M
            ),
            "bg_slope_30m_per_min": slope_30,
            "bg_slope_60m_per_min": slope_60,
            "bg_slope_change_per_min": slope_30 - slope_60,
            "carbs_active": self._decayed_sum(
                carbs, tau_minutes=self._CARB_DECAY_TAU_MIN
            ),
            "carbs_recent_30m": self._sum_within(carbs, self._RECENT_WINDOW_MIN),
            "minutes_since_last_carb": self._minutes_since_last(
                carbs, self._MAX_MINUTES_SINCE
            ),
            "carbs_expected_4h": carbs_expected_4h,
            "carbs_deficit_4h": carbs_expected_4h - carbs_actual_4h,
            "carbs_expected_next_2h": carbs_expected_next_2h,
            "insulin_active": self._linear_decay_sum(
                insulin, horizon_minutes=insulin_action_min
            ),
            "insulin_recent_30m": self._sum_within(insulin, self._RECENT_WINDOW_MIN),
            "minutes_since_last_insulin": self._minutes_since_last(
                insulin, self._MAX_MINUTES_SINCE
            ),
            "hour_sin": self._hour_sin(ref_time),
            "hour_cos": self._hour_cos(ref_time),
        }
        return _FeatureRow(**kwargs)

    # ── validation ──────────────────────────────────────────────────

    def _validate_context(self, context: FeatureContext) -> None:
        """Raise InsufficientContextError if data is too sparse or stale."""
        if not context.glucose_readings:
            raise InsufficientContextError("no_glucose_data", context)

        ref_time = context.reference_time
        latest_ts = max(
            (
                r.timestamp
                for r in context.glucose_readings
                if r.timestamp is not None
            ),
            default=None,
        )
        if latest_ts is None:
            raise InsufficientContextError("no_glucose_data", context)

        # Check staleness: max allowed age of most recent reading
        age_s = (ref_time - latest_ts).total_seconds()
        if age_s > self._MAX_BG_AGE_S:
            raise InsufficientContextError("stale_glucose_data", context)

        if len(context.glucose_readings) < self._MIN_BG_COUNT:
            raise InsufficientContextError("insufficient_glucose_count", context)

    # ── BG helpers ──────────────────────────────────────────────────

    @staticmethod
    def _extract_bg_series(
        context: FeatureContext,
    ) -> tuple[list[float], list[datetime]]:
        """Return (values, timestamps) sorted by timestamp ascending."""
        pairs: list[tuple[datetime, float]] = []
        for r in context.glucose_readings:
            if r.sgv is not None and r.timestamp is not None:
                pairs.append((r.timestamp, float(r.sgv)))
        pairs.sort(key=lambda x: x[0])
        return [v for _, v in pairs], [ts for ts, _ in pairs]

    @staticmethod
    def _mean_in_window(
        values: list[float],
        timestamps: list[datetime],
        ref_time: datetime,
        window: timedelta,
    ) -> float:
        """Mean of BG values within *window* before *ref_time*."""
        cutoff = ref_time - window
        subset = [
            v for v, ts in zip(values, timestamps, strict=False) if ts >= cutoff
        ]
        if not subset:
            return values[-1]  # fallback: latest value
        return sum(subset) / len(subset)

    @staticmethod
    def _slope_in_window(
        values: list[float],
        timestamps: list[datetime],
        ref_time: datetime,
        window: timedelta,
    ) -> float:
        """Rate of BG change (mg/dL per minute) via OLS regression.

        Returns 0.0 when fewer than 2 points are available in the window.
        """
        cutoff = ref_time - window
        subset = [
            (ts, v)
            for v, ts in zip(values, timestamps, strict=False)
            if ts >= cutoff
        ]
        if len(subset) < 2:
            return 0.0

        # Convert timestamps to minutes relative to first point
        base_minutes = subset[0][0].timestamp() / 60.0
        xs = [(ts.timestamp() / 60.0) - base_minutes for ts, _ in subset]
        ys = [v for _, v in subset]

        n = len(xs)
        x_mean = sum(xs) / n
        y_mean = sum(ys) / n
        num = sum((xs[i] - x_mean) * (ys[i] - y_mean) for i in range(n))
        den = sum((x - x_mean) ** 2 for x in xs)

        if den == 0.0:
            return 0.0
        return num / den

    # ── treatment helpers ───────────────────────────────────────────

    @classmethod
    def _treatment_entries(
        cls,
        log_entries: list[LogEntry],
        entry_type: str,
        ref_time: datetime,
        max_age_minutes: float,
    ) -> list[tuple[float, float]]:
        """Return (age_minutes, value) pairs for entries of *entry_type*.

        Entries older than *max_age_minutes* (or in the future) are dropped.
        """
        from bgmon_api.models import LogEntryType  # noqa: PLC0415

        target_type = {
            "carbs": LogEntryType.CARBS,
            "insulin": LogEntryType.INSULIN,
        }.get(entry_type)
        if target_type is None:
            return []

        pairs: list[tuple[float, float]] = []
        for entry in log_entries:
            if entry.entry_type != target_type:
                continue
            if entry.created_at is None:
                continue
            ts = entry.created_at
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
            age_min = (ref_time - ts).total_seconds() / 60.0
            if age_min < 0.0 or age_min > max_age_minutes:
                continue
            pairs.append((age_min, float(entry.value)))
        return pairs

    @staticmethod
    def _decayed_sum(
        entries: list[tuple[float, float]], *, tau_minutes: float
    ) -> float:
        """Sum of values weighted by exp(-age / tau)."""
        return sum(
            value * math.exp(-age / tau_minutes) for age, value in entries
        )

    @staticmethod
    def _linear_decay_sum(
        entries: list[tuple[float, float]], *, horizon_minutes: float
    ) -> float:
        """Sum of values weighted by remaining action (1 - age / horizon)."""
        if horizon_minutes <= 0.0:
            return 0.0
        return sum(
            value * max(0.0, 1.0 - age / horizon_minutes)
            for age, value in entries
        )

    @staticmethod
    def _sum_within(
        entries: list[tuple[float, float]], max_age_minutes: float
    ) -> float:
        """Sum of values younger than *max_age_minutes*."""
        return sum(value for age, value in entries if age <= max_age_minutes)

    @staticmethod
    def _minutes_since_last(
        entries: list[tuple[float, float]], cap_minutes: float
    ) -> float:
        """Age of the most recent entry, capped at *cap_minutes* when absent."""
        if not entries:
            return cap_minutes
        return min(min(age for age, _ in entries), cap_minutes)

    @staticmethod
    def _expected_carbs(
        profile: tuple[float, ...] | None,
        ref_time: datetime,
        start_offset_min: float,
        end_offset_min: float,
    ) -> float:
        """Integrate the hourly carb profile over a window around *ref_time*.

        *start_offset_min*/*end_offset_min* are minutes relative to
        *ref_time* (negative = past).  Returns 0.0 when no profile is set.
        """
        if not profile:
            return 0.0
        total = 0.0
        cur = ref_time + timedelta(minutes=start_offset_min)
        end = ref_time + timedelta(minutes=end_offset_min)
        while cur < end:
            next_hour = cur.replace(
                minute=0, second=0, microsecond=0
            ) + timedelta(hours=1)
            seg_end = min(next_hour, end)
            minutes = (seg_end - cur).total_seconds() / 60.0
            total += profile[cur.hour % len(profile)] * minutes / 60.0
            cur = seg_end
        return total

    # ── settings helpers ────────────────────────────────────────────

    @staticmethod
    def _insulin_action_hours(context: FeatureContext) -> float:
        if context.global_settings is not None:
            return float(context.global_settings.insulin_action_hours)
        return 4.0  # default

    # ── time-of-day encoding ────────────────────────────────────────

    @staticmethod
    def _hour_sin(reference_time: datetime) -> float:
        """sin(2π × hour / 24) — cyclical hour-of-day encoding."""
        hour = reference_time.hour + reference_time.minute / 60.0
        return math.sin(2.0 * math.pi * hour / 24.0)

    @staticmethod
    def _hour_cos(reference_time: datetime) -> float:
        """cos(2π × hour / 24) — cyclical hour-of-day encoding."""
        hour = reference_time.hour + reference_time.minute / 60.0
        return math.cos(2.0 * math.pi * hour / 24.0)

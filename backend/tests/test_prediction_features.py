"""Tests for prediction feature engineering (v2).

Covers:
- Insufficient-context failure paths
- BG block features (latest, means, slopes, slope change)
- Time-aware treatment features (active carbs/insulin, recent sums, recency)
- Time-of-day encoding
- Sparse / edge cases
- Feature vector shape and determinism
"""

import math
from datetime import UTC, datetime, timedelta

import pytest

from bgmon_api.models import (
    BasalRateHistory,
    GlobalSettings,
    GlucoseReading,
    LogEntry,
    LogEntryType,
)
from bgmon_api.services.feature_builder import (
    FeatureBuilder,
    FeatureContext,
    InsufficientContextError,
    feature_names,
)


def _make_bg(timestamp: datetime, sgv: int) -> GlucoseReading:
    reading = GlucoseReading()
    reading.timestamp = timestamp
    reading.sgv = sgv
    reading.source = "test"
    return reading


def _make_log(
    created_at: datetime, entry_type: LogEntryType, value: float, unit: str = "g",
) -> LogEntry:
    entry = LogEntry()
    entry.user_id = 1
    entry.entry_type = entry_type
    entry.value = value
    entry.unit = unit
    entry.created_at = created_at
    return entry


def _normal_history_fixture() -> FeatureContext:
    """6 hours of BG history, log entries within 2h window, basal rate set."""
    now = datetime.now(UTC)
    base = now - timedelta(hours=6)

    bg_values = [
        120, 118, 115, 112, 110, 108, 105, 103, 100, 98,
        95, 93, 90, 88, 85, 82, 80, 78, 75, 72,
        70, 80, 95, 110, 125, 140, 155, 170, 180, 175,
        165, 150, 140, 130, 125, 120,
    ]
    bg_readings = [
        _make_bg(base + timedelta(minutes=i * 10), bg_values[i])
        for i in range(len(bg_values))
    ]

    # Log entries within last 2 hours (relative to now)
    log_entries = [
        _make_log(now - timedelta(minutes=90), LogEntryType.CARBS, 30.0, "g"),
        _make_log(now - timedelta(minutes=85), LogEntryType.INSULIN, 3.0, "U"),
        _make_log(now - timedelta(minutes=90), LogEntryType.BASAL, 1.0, "U/h"),
        _make_log(now - timedelta(minutes=30), LogEntryType.CARBS, 20.0, "g"),
        _make_log(now - timedelta(minutes=25), LogEntryType.INSULIN, 2.0, "U"),
    ]

    basal_rate = BasalRateHistory()
    basal_rate.user_id = 1
    basal_rate.rate = 1.0
    basal_rate.unit = "U/h"
    basal_rate.changed_at = base - timedelta(days=1)

    settings = GlobalSettings()
    settings.insulin_action_hours = 4.0
    settings.correction_factor = 50.0

    return FeatureContext(
        glucose_readings=bg_readings,
        log_entries=log_entries,
        basal_rate=basal_rate,
        global_settings=settings,
        reference_time=now,
    )


def _sparse_log_fixture() -> FeatureContext:
    """Minimal: only 3 BG readings, 1 log entry, no basal."""
    now = datetime.now(UTC)
    base = now - timedelta(hours=1)
    bg_readings = [
        _make_bg(base, 120),
        _make_bg(base + timedelta(minutes=15), 130),
        _make_bg(base + timedelta(minutes=30), 118),
    ]
    log_entries = [
        _make_log(base, LogEntryType.CARBS, 15.0, "g"),
    ]
    return FeatureContext(
        glucose_readings=bg_readings,
        log_entries=log_entries,
        basal_rate=None,
        global_settings=None,
        reference_time=now,
    )


def _no_data_fixture() -> FeatureContext:
    return FeatureContext(
        glucose_readings=[],
        log_entries=[],
        basal_rate=None,
        global_settings=None,
        reference_time=datetime.now(UTC),
    )


def _stale_bg_fixture() -> FeatureContext:
    """BG readings >30 min old relative to reference_time."""
    now = datetime.now(UTC)
    base = now - timedelta(hours=12)
    bg_readings = [
        _make_bg(base + timedelta(minutes=i * 10), 100 + i * 2)
        for i in range(6)
    ]
    return FeatureContext(
        glucose_readings=bg_readings,
        log_entries=[],
        basal_rate=None,
        global_settings=None,
        reference_time=now,
    )


# ── no-data / stale tests (failing-first) ─────────────────────────────


class TestInsufficientContext:
    """InsufficientContextError is raised when data is missing or stale."""

    def test_no_data_raises_insufficient_context(self):
        ctx = _no_data_fixture()
        with pytest.raises(InsufficientContextError) as exc_info:
            FeatureBuilder().build_features(ctx)
        assert exc_info.value.reason == "no_glucose_data"

    def test_stale_bg_raises_insufficient_context(self):
        ctx = _stale_bg_fixture()
        with pytest.raises(InsufficientContextError) as exc_info:
            FeatureBuilder().build_features(ctx)
        assert exc_info.value.reason == "stale_glucose_data"

    def test_insufficient_context_is_runtime_error(self):
        assert issubclass(InsufficientContextError, RuntimeError)

    def test_insufficient_context_carries_reason_and_context(self):
        ctx = _no_data_fixture()
        with pytest.raises(InsufficientContextError) as exc_info:
            FeatureBuilder().build_features(ctx)
        assert exc_info.value.reason == "no_glucose_data"
        assert exc_info.value.context is ctx


# ── BG feature extraction tests ───────────────────────────────────────


class TestBgFeatureExtraction:
    """BG block feature values are computed from history correctly."""

    def test_latest_bg_extracted(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        assert result.latest_bg == 120

    def test_bg_mean_30m_extracted(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        # Last 3 values at -30, -20, -10 min: 130, 125, 120 → mean = 125
        assert result.bg_mean_30m == pytest.approx(125.0)

    def test_bg_mean_120m_extracted(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        assert result.bg_mean_120m > 0

    def test_bg_slope_30m_extracted(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        # Last 3 values: 130, 125, 120 over 20 min → slope = -0.5
        assert result.bg_slope_30m_per_min == pytest.approx(-0.5)

    def test_bg_slope_change_is_difference_of_slopes(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        assert result.bg_slope_change_per_min == pytest.approx(
            result.bg_slope_30m_per_min - result.bg_slope_60m_per_min
        )


# ── treatment feature extraction tests ────────────────────────────────


class TestTreatmentFeatureExtraction:
    """Time-aware carb/insulin features use decay and recency."""

    def test_carbs_active_decays_with_age(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        # 30 g at -90 min, 20 g at -30 min, tau = 60 min
        expected = 30.0 * math.exp(-90 / 60) + 20.0 * math.exp(-30 / 60)
        assert result.carbs_active == pytest.approx(expected)

    def test_carbs_recent_30m_sums_only_last_30_min(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        assert result.carbs_recent_30m == pytest.approx(20.0)

    def test_minutes_since_last_carb(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        assert result.minutes_since_last_carb == pytest.approx(30.0)

    def test_insulin_active_linear_decay_over_action_hours(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        # 3 U at -85 min, 2 U at -25 min, action window 240 min
        expected = 3.0 * (1 - 85 / 240) + 2.0 * (1 - 25 / 240)
        assert result.insulin_active == pytest.approx(expected)

    def test_insulin_recent_30m_sums_only_last_30_min(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        assert result.insulin_recent_30m == pytest.approx(2.0)

    def test_minutes_since_last_insulin(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        assert result.minutes_since_last_insulin == pytest.approx(25.0)

    def test_basal_entries_are_ignored(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        # The BASAL log entry (1.0) must not leak into insulin features.
        assert result.insulin_recent_30m == pytest.approx(2.0)


# ── meal-time profile features ────────────────────────────────────────


class TestMealProfileFeatures:
    """Expected-carb features compare the learned hourly profile to today."""

    @staticmethod
    def _ctx_with_profile(profile, now=None):
        now = now or datetime(2026, 7, 10, 8, 0, 0, tzinfo=UTC)
        base = now - timedelta(hours=2)
        bg_readings = [
            _make_bg(base + timedelta(minutes=i * 10), 120)
            for i in range(13)
        ]
        return FeatureContext(
            glucose_readings=bg_readings,
            log_entries=[],
            basal_rate=None,
            global_settings=None,
            reference_time=now,
            carbs_hourly_profile=tuple(profile),
        )

    def test_no_profile_gives_zero_expected_carbs(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        assert result.carbs_expected_4h == 0.0
        assert result.carbs_expected_next_2h == 0.0
        assert result.carbs_deficit_4h == pytest.approx(-50.0)  # 0 - 50 logged

    def test_expected_carbs_integrate_hourly_profile(self):
        # 60 g in every hour → 4 h window = 240 g, next 2 h = 120 g
        profile = [60.0] * 24
        ctx = self._ctx_with_profile(profile)
        result = FeatureBuilder().build_features(ctx)
        assert result.carbs_expected_4h == pytest.approx(240.0)
        assert result.carbs_expected_next_2h == pytest.approx(120.0)
        assert result.carbs_deficit_4h == pytest.approx(240.0)

    def test_deficit_detects_missing_meal(self):
        # Breakfast profile: 60 g at 07:00 UTC, nothing else.
        profile = [0.0] * 24
        profile[7] = 60.0
        # Now 08:00 UTC → last 4 h include 07:00-08:00 = 60 g expected.
        ctx = self._ctx_with_profile(profile)
        result = FeatureBuilder().build_features(ctx)
        assert result.carbs_expected_4h == pytest.approx(60.0)
        assert result.carbs_deficit_4h == pytest.approx(60.0)

        # Same profile, but breakfast was logged at 07:15 → deficit 0.
        now = datetime(2026, 7, 10, 8, 0, 0, tzinfo=UTC)
        base = now - timedelta(hours=2)
        ctx_logged = FeatureContext(
            glucose_readings=[
                _make_bg(base + timedelta(minutes=i * 10), 120) for i in range(13)
            ],
            log_entries=[
                _make_log(now - timedelta(minutes=45), LogEntryType.CARBS, 60.0, "g")
            ],
            basal_rate=None,
            global_settings=None,
            reference_time=now,
            carbs_hourly_profile=tuple(profile),
        )
        result_logged = FeatureBuilder().build_features(ctx_logged)
        assert result_logged.carbs_deficit_4h == pytest.approx(0.0)

    def test_profile_without_carbs_logged_keeps_expected_next(self):
        profile = [0.0] * 24
        profile[9] = 40.0
        # Now 08:00 UTC → next 2 h cover 08:00-10:00 = 40 g expected at 09:00.
        ctx = self._ctx_with_profile(profile)
        result = FeatureBuilder().build_features(ctx)
        assert result.carbs_expected_next_2h == pytest.approx(40.0)


# ── time-of-day features ──────────────────────────────────────────────


class TestTimeOfDayFeatures:
    """Cyclical hour-of-day encoding is deterministic."""

    @staticmethod
    def _build_ctx_for_hour(hour: int) -> FeatureContext:
        ref_time = datetime(2026, 7, 10, hour, 0, 0, tzinfo=UTC)
        bg_readings = [
            _make_bg(ref_time - timedelta(minutes=i * 10), 100 + i)
            for i in range(36)
        ]
        return FeatureContext(
            glucose_readings=bg_readings,
            log_entries=[],
            basal_rate=None,
            global_settings=None,
            reference_time=ref_time,
        )

    def test_hour_sine_at_midnight(self):
        ctx = self._build_ctx_for_hour(0)
        result = FeatureBuilder().build_features(ctx)
        assert result.hour_sin == pytest.approx(0.0, abs=1e-3)

    def test_hour_cosine_at_midnight(self):
        ctx = self._build_ctx_for_hour(0)
        result = FeatureBuilder().build_features(ctx)
        assert result.hour_cos == pytest.approx(1.0, abs=1e-3)

    def test_hour_sine_at_6am(self):
        ctx = self._build_ctx_for_hour(6)
        result = FeatureBuilder().build_features(ctx)
        assert result.hour_sin == pytest.approx(1.0, abs=1e-3)

    def test_hour_cosine_at_6am(self):
        ctx = self._build_ctx_for_hour(6)
        result = FeatureBuilder().build_features(ctx)
        assert result.hour_cos == pytest.approx(0.0, abs=1e-3)


# ── sparse / edge case tests ──────────────────────────────────────────


class TestSparseLogBehavior:
    """Correct handling of minimal history."""

    def test_sparse_log_returns_features_not_exception(self):
        ctx = _sparse_log_fixture()
        result = FeatureBuilder().build_features(ctx)
        assert result.latest_bg == 118
        assert result.carbs_active == pytest.approx(15.0 * math.exp(-1.0))
        assert result.carbs_recent_30m == 0.0
        assert result.insulin_active == 0.0
        assert result.insulin_recent_30m == 0.0

    def test_sparse_log_minutes_since_capped_when_absent(self):
        ctx = _sparse_log_fixture()
        result = FeatureBuilder().build_features(ctx)
        assert result.minutes_since_last_carb == pytest.approx(60.0)
        assert result.minutes_since_last_insulin == pytest.approx(240.0)

    def test_sparse_log_bg_mean_stable(self):
        """Given: 3 BG readings → Then: bg_mean_30m from last reading in window.

        The 3 readings are at now-60, now-45, now-30. The 30min window is
        [now-30, now], so only the last reading (118) qualifies.
        """
        ctx = _sparse_log_fixture()
        result = FeatureBuilder().build_features(ctx)
        assert result.bg_mean_30m == pytest.approx(118.0)

    def test_sparse_log_slope(self):
        ctx = _sparse_log_fixture()
        result = FeatureBuilder().build_features(ctx)
        # Only 1 point in 30min window → slope = 0
        assert result.bg_slope_30m_per_min == 0.0

    def test_no_log_entries(self):
        now = datetime.now(UTC)
        base = now - timedelta(hours=2)
        ctx = FeatureContext(
            glucose_readings=[
                _make_bg(base + timedelta(minutes=i * 10), 100 + i)
                for i in range(12)
            ],
            log_entries=[],
            basal_rate=None,
            global_settings=None,
            reference_time=now,
        )
        result = FeatureBuilder().build_features(ctx)
        assert result.carbs_active == 0.0
        assert result.insulin_active == 0.0
        assert result.minutes_since_last_carb == pytest.approx(240.0)
        assert result.minutes_since_last_insulin == pytest.approx(240.0)


# ── feature vector / matrix tests ─────────────────────────────────────


class TestFeatureVectorShape:
    """Feature vectors are deterministic and correctly shaped."""

    def test_feature_names_are_exhaustive(self):
        names = feature_names()
        expected = {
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
        }
        actual = set(names)
        missing = expected - actual
        extra = actual - expected
        assert not missing, f"Missing features: {missing}"
        assert not extra, f"Extra features: {extra}"

    def test_feature_vector_length_is_18(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        vec = result.to_feature_vector()
        assert len(vec) == 18

    def test_feature_vector_is_deterministic(self):
        ctx = _normal_history_fixture()
        v1 = FeatureBuilder().build_features(ctx).to_feature_vector()
        v2 = FeatureBuilder().build_features(ctx).to_feature_vector()
        assert v1 == v2

    def test_feature_matrix_for_horizons(self):
        ctx = _normal_history_fixture()
        builder = FeatureBuilder()
        result = builder.build_features(ctx)
        matrix = result.to_feature_matrix()
        assert len(matrix) == 1
        assert len(matrix[0]) == 18

    def test_multiple_horizons_same_features(self):
        ctx = _normal_history_fixture()
        builder = FeatureBuilder()
        r1 = builder.build_features(ctx, horizon_minutes=60)
        r2 = builder.build_features(ctx, horizon_minutes=120)
        assert r1.to_feature_vector() == r2.to_feature_vector()


# ── numeric precision ─────────────────────────────────────────────────


class TestFeaturePrecision:
    """Feature values are computed with acceptable precision."""

    def test_bg_stats_are_finite(self):
        ctx = _normal_history_fixture()
        result = FeatureBuilder().build_features(ctx)
        assert math.isfinite(result.latest_bg)
        assert math.isfinite(result.bg_mean_30m)
        assert math.isfinite(result.bg_slope_30m_per_min)

    def test_slope_zero_for_flat_line(self):
        now = datetime.now(UTC)
        base = now - timedelta(hours=2)
        ctx = FeatureContext(
            glucose_readings=[
                _make_bg(base + timedelta(minutes=i * 10), 100)
                for i in range(12)
            ],
            log_entries=[],
            basal_rate=None,
            global_settings=None,
            reference_time=now,
        )
        result = FeatureBuilder().build_features(ctx)
        assert result.bg_slope_30m_per_min == pytest.approx(0.0)
        assert result.bg_slope_60m_per_min == pytest.approx(0.0)
        assert result.bg_slope_change_per_min == pytest.approx(0.0)

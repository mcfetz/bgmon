"""Dashboard blueprint — glucose current value, history, stats."""

from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from typing import Any
from zoneinfo import ZoneInfo

from flask import Blueprint, jsonify, request
from flask import Response as FlaskResponse

from bgmon_api.auth_utils import get_current_user
from bgmon_api.config import Config
from bgmon_api.models import (
    BasalRateHistory,
    GlobalSettings,
    GlucoseReading,
    LogEntry,
    LogEntryType,
    PredictionPoint,
    PredictionRun,
    Threshold,
    User,
    UserRole,
)
from bgmon_api.utils import compute_glucose_stats, parse_iso_datetime, transactional_session

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/current", methods=["GET"])
def current() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    reading = (
        GlucoseReading.query.order_by(GlucoseReading.timestamp.desc()).first()
    )
    if reading is None:
        return jsonify({"error": "no data"}), HTTPStatus.NOT_FOUND

    return jsonify({
        "sgv": reading.sgv,
        "trend": reading.trend,
        "direction": reading.direction,
        "timestamp": reading.timestamp.isoformat() if reading.timestamp else None,
        "compression_warning": reading.is_compression_low,
    })


def _query_and_downsample(
    start_dt: datetime, end_dt: datetime
) -> tuple[list, int]:
    """Query glucose readings and downsample for large time ranges.

    Aims for ~300-400 data points regardless of range duration.
    """
    duration_hours = (end_dt - start_dt).total_seconds() / 3600

    if duration_hours <= 6:
        step = 1
    elif duration_hours <= 24:
        step = 5
    elif duration_hours <= 72:
        step = 15
    else:
        step = 30

    readings = (
        GlucoseReading.query
        .filter(GlucoseReading.timestamp >= start_dt)
        .filter(GlucoseReading.timestamp <= end_dt)
        .order_by(GlucoseReading.timestamp.asc())
        .all()
    )

    if step == 1 or len(readings) <= 400:
        return readings, step

    result: list = []
    for i, r in enumerate(readings):
        if i == 0 or i == len(readings) - 1 or i % step == 0:
            result.append(r)

    return result, step


@dashboard_bp.route("/history", methods=["GET"])
def history() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    start = request.args.get("start")
    end = request.args.get("end")

    if start and end:
        from datetime import datetime
        try:
            start_dt = parse_iso_datetime(start)
            end_dt = parse_iso_datetime(end)
        except ValueError:
            return jsonify({"error": "invalid date format"}), HTTPStatus.BAD_REQUEST
        if start_dt is None or end_dt is None:
            return jsonify({"error": "invalid date format"}), HTTPStatus.BAD_REQUEST

        readings, step = _query_and_downsample(start_dt, end_dt)
    else:
        from datetime import UTC, datetime, timedelta
        since = datetime.now(UTC) - timedelta(hours=24)
        readings, step = _query_and_downsample(since, datetime.now(UTC))

    return jsonify([
        {
            "sgv": r.sgv,
            "trend": r.trend,
            "direction": r.direction,
            "timestamp": r.timestamp.isoformat() if r.timestamp else None,
        }
        for r in readings
    ])


@dashboard_bp.route("/logs", methods=["GET"])
def logs() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    start = request.args.get("start")
    end = request.args.get("end")

    patient = User.query.filter_by(role=UserRole.PATIENT).first()
    if not patient:
        return jsonify([])

    if start and end:
        from datetime import datetime
        try:
            start_dt = parse_iso_datetime(start)
            end_dt = parse_iso_datetime(end)
        except ValueError:
            return jsonify({"error": "invalid date format"}), HTTPStatus.BAD_REQUEST

        entries = (
            LogEntry.query
            .filter_by(user_id=patient.id)
            .filter(LogEntry.created_at >= start_dt)
            .filter(LogEntry.created_at <= end_dt)
            .order_by(LogEntry.created_at.asc())
            .all()
        )
    else:
        from datetime import UTC, datetime, timedelta
        since = datetime.now(UTC) - timedelta(hours=24)
        entries = (
            LogEntry.query
            .filter_by(user_id=patient.id)
            .filter(LogEntry.created_at >= since)
            .order_by(LogEntry.created_at.asc())
            .all()
        )

    return jsonify([
        {
            "id": e.id,
            "entry_type": e.entry_type.value,
            "value": e.value,
            "unit": e.unit,
            "notes": e.notes,
            "created_at": e.created_at.isoformat() if e.created_at else None,
        }
        for e in entries
    ])


# ── predictions ───────────────────────────────────────────────────────


@dashboard_bp.route("/predictions", methods=["GET"])
def predictions() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    """Return blood-glucose forecast for a requested horizon.

    Query params:
        minutes (int): forecast horizon in minutes (default: 60).
                       Must be a positive integer matching one of the
                       configured ``BGMON_ML_HORIZONS`` values.

    Returns structured responses keyed by outcome kind:
        - ``ready``: 200 with run metadata + ordered future points
        - ``disabled``: 503 with status/reason
        - ``unavailable``: 503 with status/reason
        - ``insufficient_context``: 422 with status/reason
        - ``invalid minutes``: 400 with error message
    """
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    # ── parse & validate minutes ───────────────────────────────────────
    minutes_raw = request.args.get("minutes", "")
    if not minutes_raw:
        return jsonify({"error": "missing_query_param", "param": "minutes"}), HTTPStatus.BAD_REQUEST

    try:
        minutes = int(minutes_raw)
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_minutes", "value": minutes_raw}), HTTPStatus.BAD_REQUEST

    horizons = Config.ml_horizons()
    if minutes not in horizons:
        return jsonify({
            "error": "unsupported_horizon",
            "value": minutes,
            "supported": horizons,
        }), HTTPStatus.BAD_REQUEST

    if minutes <= 0:
        return jsonify({"error": "invalid_minutes", "value": minutes}), HTTPStatus.BAD_REQUEST

    # ── find patient & gather context ──────────────────────────────────
    patient = User.query.filter_by(role=UserRole.PATIENT).first()
    if not patient:
        return jsonify({"error": "no_patient"}), HTTPStatus.NOT_FOUND

    # Fetch recent glucose readings (last 6h for feature window)
    now = datetime.now(UTC)
    window_start = now - timedelta(hours=6)
    glucose_readings = (
        GlucoseReading.query
        .filter(GlucoseReading.timestamp >= window_start)
        .order_by(GlucoseReading.timestamp.asc())
        .all()
    )

    # Fetch recent log entries (last 4h for carb/insulin windows)
    log_window_start = now - timedelta(hours=4)
    log_entries = (
        LogEntry.query
        .filter_by(user_id=patient.id)
        .filter(LogEntry.created_at >= log_window_start)
        .order_by(LogEntry.created_at.asc())
        .all()
    )

    basal_rate = (
        BasalRateHistory.query
        .filter_by(user_id=patient.id)
        .order_by(BasalRateHistory.changed_at.desc())
        .first()
    )

    global_settings = GlobalSettings.query.first()

    # ── build context & call predictor ─────────────────────────────────
    from bgmon_api.services.feature_builder import FeatureContext
    from bgmon_api.services.predictor import (
        DisabledOutcome,
        InsufficientContextOutcome,
        ReadyOutcome,
        UnavailableOutcome,
        predict,
    )

    context = FeatureContext(
        glucose_readings=glucose_readings,
        log_entries=log_entries,
        basal_rate=basal_rate,
        global_settings=global_settings,
        reference_time=now,
    )

    outcome = predict(
        user_id=patient.id,
        feature_context=context,
        horizon_minutes=minutes,
    )

    # ── map outcome to HTTP response ───────────────────────────────────
    match outcome:
        case DisabledOutcome():
            return jsonify({
                "status": outcome.kind,
                "reason": outcome.reason,
            }), HTTPStatus.SERVICE_UNAVAILABLE

        case UnavailableOutcome():
            return jsonify({
                "status": outcome.kind,
                "reason": outcome.reason,
            }), HTTPStatus.SERVICE_UNAVAILABLE

        case InsufficientContextOutcome():
            return jsonify({
                "status": outcome.kind,
                "reason": outcome.reason,
            }), HTTPStatus.UNPROCESSABLE_ENTITY

        case ReadyOutcome():
            # Query the persisted run + points
            run = PredictionRun.query.filter_by(id=outcome.run_id).first()
            if not run:
                return jsonify({
                    "status": "unavailable",
                    "reason": "run_not_found",
                }), HTTPStatus.SERVICE_UNAVAILABLE

            points = (
                PredictionPoint.query
                .filter_by(run_id=run.id)
                .order_by(PredictionPoint.timestamp)
                .all()
            )

            # Read model metrics from manifest
            model_mae: float | None = None
            baseline_mae: float | None = None
            try:
                import json as _json
                from pathlib import Path as _Path

                manifest_path = _Path(Config.model_dir()) / "manifest.json"
                if manifest_path.exists():
                    manifest = _json.loads(manifest_path.read_text())
                    for m in manifest.get("metrics", []):
                        if m.get("horizon_minutes") == run.horizon_minutes:
                            model_mae = m["model_mae"]
                            baseline_mae = m.get("baseline_mae")
                            break
            except Exception:
                pass

            return jsonify({
                "status": outcome.kind,
                "run_id": run.id,
                "generated_at": run.generated_at.isoformat() if run.generated_at else None,
                "context_end_at": run.context_end_at.isoformat() if run.context_end_at else None,
                "horizon_minutes": run.horizon_minutes,
                "model_version": run.model_version,
                "model_mae": model_mae,
                "baseline_mae": baseline_mae,
                "reused": outcome.reused,
                "points": [
                    {
                        "timestamp": p.timestamp.isoformat() if p.timestamp else None,
                        "predicted_sgv": p.predicted_sgv,
                        "lower_bound": p.lower_bound,
                        "upper_bound": p.upper_bound,
                    }
                    for p in points
                ],
            })

        case _:
            return jsonify({
                "status": "error",
                "reason": "unexpected_outcome",
            }), HTTPStatus.INTERNAL_SERVER_ERROR


def _calculate_weekly_scores(
    patient_id: int, low: int, high: int, days: int = 7
) -> list[dict[str, Any]]:
    """Calculate daily scores for the last N days (oldest first)."""
    from datetime import date as date_cls
    from datetime import timedelta

    from bgmon_api.extensions import db
    from bgmon_api.models import GlucoseReading, LogEntry, LogEntryType

    today = date_cls.today()
    overall_start = datetime.combine(
        today - timedelta(days=days - 1), datetime.min.time()
    ).replace(tzinfo=UTC)
    overall_end = datetime.combine(
        today + timedelta(days=1), datetime.min.time()
    ).replace(tzinfo=UTC)

    all_logs = (
        db.session.execute(
            db.select(LogEntry)
            .where(LogEntry.user_id == patient_id)
            .where(LogEntry.created_at >= overall_start)
            .where(LogEntry.created_at < overall_end)
            .where(LogEntry.entry_type.in_(
                [LogEntryType.CARBS, LogEntryType.INSULIN, LogEntryType.BASAL]
            ))
        )
        .scalars()
        .all()
    )

    all_readings = (
        GlucoseReading.query
        .filter(GlucoseReading.timestamp >= overall_start)
        .filter(GlucoseReading.timestamp < overall_end)
        .order_by(GlucoseReading.timestamp.asc())
        .all()
    )

    logs_by_day: dict[str, list] = {}
    for log in all_logs:
        day_key = log.created_at.astimezone(UTC).strftime("%Y-%m-%d")
        logs_by_day.setdefault(day_key, []).append(log)

    readings_by_day: dict[str, list[int]] = {}
    for r in all_readings:
        day_key = r.timestamp.astimezone(UTC).strftime("%Y-%m-%d")
        readings_by_day.setdefault(day_key, []).append(r.sgv)

    result: list[dict[str, Any]] = []
    for i in range(days - 1, -1, -1):
        day = today - timedelta(days=i)
        day_key = day.isoformat()
        day_logs = logs_by_day.get(day_key, [])
        day_values = readings_by_day.get(day_key, [])

        entry_count = len(day_logs)
        types_logged = {log.entry_type for log in day_logs}
        all_three = (
            LogEntryType.CARBS in types_logged
            and LogEntryType.INSULIN in types_logged
            and LogEntryType.BASAL in types_logged
        )

        carbs_logs = [log for log in day_logs if log.entry_type == LogEntryType.CARBS]
        insulin_logs = [log for log in day_logs if log.entry_type == LogEntryType.INSULIN]
        timely = 0
        for ins in insulin_logs:
            for c in carbs_logs:
                if abs((ins.created_at - c.created_at).total_seconds()) <= 900:
                    timely += 1
                    break

        in_range = sum(1 for v in day_values if low <= v <= high)
        range_hours = in_range * 5 // 60

        day_tir = None
        if day_values:
            day_tir = round(in_range / len(day_values) * 100, 1)

        total = 0
        total += min(entry_count, 10) * 2
        if all_three:
            total += 10
        total += min(timely, 3) * 3
        total += range_hours
        if day_tir is not None:
            if day_tir >= 90:
                total += 25
            elif day_tir >= 80:
                total += 15

        result.append({
            "date": day.isoformat(),
            "total": total,
            "is_today": i == 0,
        })

    return result


def _calculate_achievements(patient_id: int, low: int, high: int) -> list[dict[str, Any]]:
    """Check which achievements are unlocked based on patient data."""
    from datetime import date as date_cls
    from datetime import timedelta

    from bgmon_api.extensions import db
    from bgmon_api.models import GlobalSettings, LogEntry, LogEntryType

    achievements: list[dict[str, Any]] = [
        {
            "id": "bronze_streak",
            "name": "Bronze-Streak",
            "icon": "🥉",
            "description": "4 Stunden im grünen Bereich",
        },
        {
            "id": "gold_streak",
            "name": "Gold-Streak",
            "icon": "🥇",
            "description": "24 Stunden im grünen Bereich",
        },
        {
            "id": "perfect_day",
            "name": "Perfekter Tag",
            "icon": "⭐",
            "description": "TIR ≥ 95% an einem Tag",
        },
        {
            "id": "fire_streak",
            "name": "Feuer-Streak",
            "icon": "🔥",
            "description": "7 Tage mit TIR ≥ 80%",
        },
        {
            "id": "data_freak",
            "name": "Daten-Freak",
            "icon": "📊",
            "description": "30 Tage alle 3 Typen erfasst",
        },
        {
            "id": "early_bird",
            "name": "Frühaufsteher",
            "icon": "🌅",
            "description": "Eintrag vor 7 Uhr morgens",
        },
        {
            "id": "marksman",
            "name": "Zielsicher",
            "icon": "🎯",
            "description": "10 Tage mit TIR ≥ 80%",
        },
        {
            "id": "first_steps",
            "name": "Erste Schritte",
            "icon": "👣",
            "description": "7 Tage am Stück erfasst",
        },
    ]

    settings = GlobalSettings.query.first()
    best_streak_intervals = settings.best_streak_hours if settings else 0

    today = date_cls.today()
    days_to_check = 30
    overall_start = datetime.combine(
        today - timedelta(days=days_to_check - 1), datetime.min.time()
    ).replace(tzinfo=UTC)
    overall_end = datetime.combine(
        today + timedelta(days=1), datetime.min.time()
    ).replace(tzinfo=UTC)

    all_logs = (
        db.session.execute(
            db.select(LogEntry)
            .where(LogEntry.user_id == patient_id)
            .where(LogEntry.created_at >= overall_start)
            .where(LogEntry.created_at < overall_end)
        )
        .scalars()
        .all()
    )

    all_readings = (
        GlucoseReading.query
        .filter(GlucoseReading.timestamp >= overall_start)
        .filter(GlucoseReading.timestamp < overall_end)
        .order_by(GlucoseReading.timestamp.asc())
        .all()
    )

    logs_by_day: dict[str, list] = {}
    for log in all_logs:
        day_key = log.created_at.astimezone(UTC).strftime("%Y-%m-%d")
        logs_by_day.setdefault(day_key, []).append(log)

    readings_by_day: dict[str, list[int]] = {}
    for r in all_readings:
        day_key = r.timestamp.astimezone(UTC).strftime("%Y-%m-%d")
        readings_by_day.setdefault(day_key, []).append(r.sgv)

    perfect_days = 0
    good_days = 0
    complete_days = 0
    max_consecutive = 0
    early_entry = False

    for i in range(days_to_check - 1, -1, -1):
        day = today - timedelta(days=i)
        day_key = day.isoformat()
        day_logs = logs_by_day.get(day_key, [])
        day_values = readings_by_day.get(day_key, [])

        if day_logs:
            has_early = any(log.created_at.hour < 7 for log in day_logs)
            if has_early:
                early_entry = True

            types = {log.entry_type for log in day_logs}
            if (
                LogEntryType.CARBS in types
                and LogEntryType.INSULIN in types
                and LogEntryType.BASAL in types
            ):
                complete_days += 1
            else:
                complete_days = 0
            max_consecutive = max(max_consecutive, complete_days)

        if day_values:
            in_range = sum(1 for v in day_values if low <= v <= high)
            tir = in_range / len(day_values) * 100
            if tir >= 95:
                perfect_days += 1
            if tir >= 80:
                good_days += 1

    for a in achievements:
        a["unlocked"] = False

    if best_streak_intervals >= 16:
        achievements[0]["unlocked"] = True
    if best_streak_intervals >= 96:
        achievements[1]["unlocked"] = True
    if perfect_days >= 1:
        achievements[2]["unlocked"] = True
    if good_days >= 7:
        achievements[3]["unlocked"] = True
    if max_consecutive >= 30:
        achievements[4]["unlocked"] = True
    if early_entry:
        achievements[5]["unlocked"] = True
    if good_days >= 10:
        achievements[6]["unlocked"] = True
    if max_consecutive >= 7:
        achievements[7]["unlocked"] = True

    return achievements


def _calculate_daily_score(
    patient_id: int, low: int, high: int, today_values: list[float], tir_percent: float | None
) -> dict[str, Any]:
    from datetime import date as date_cls

    from bgmon_api.extensions import db
    from bgmon_api.models import LogEntry, LogEntryType

    today_start = datetime.combine(date_cls.today(), datetime.min.time()).replace(tzinfo=UTC)

    today_logs = (
        db.session.execute(
            db.select(LogEntry)
            .where(LogEntry.user_id == patient_id)
            .where(LogEntry.created_at >= today_start)
            .where(LogEntry.entry_type.in_(
                [LogEntryType.CARBS, LogEntryType.INSULIN, LogEntryType.BASAL]
            ))
        )
        .scalars()
        .all()
    )

    breakdown: list[dict[str, Any]] = []
    total = 0

    entry_count = len(today_logs)
    entry_pts = min(entry_count, 10) * 2
    if entry_pts:
        breakdown.append({"label": "Einträge erfasst", "points": entry_pts, "count": entry_count})
    total += entry_pts

    types_logged = {log.entry_type for log in today_logs}
    if (
        LogEntryType.CARBS in types_logged
        and LogEntryType.INSULIN in types_logged
        and LogEntryType.BASAL in types_logged
    ):
        breakdown.append({"label": "Alle 3 Typen", "points": 10})
        total += 10

    carbs_logs = [log for log in today_logs if log.entry_type == LogEntryType.CARBS]
    insulin_logs = [log for log in today_logs if log.entry_type == LogEntryType.INSULIN]
    timely = 0
    for ins in insulin_logs:
        for c in carbs_logs:
            if abs((ins.created_at - c.created_at).total_seconds()) <= 900:
                timely += 1
                break
    if timely:
        timely_pts = min(timely, 3) * 3
        breakdown.append({"label": "Pünktlich (< 15 Min)", "points": timely_pts, "count": timely})
        total += timely_pts

    in_range_count = sum(1 for v in today_values if low <= v <= high)
    range_hours = in_range_count * 5 // 60
    if range_hours:
        breakdown.append({"label": "Stunden in Range", "points": range_hours, "count": range_hours})
        total += range_hours

    if tir_percent is not None:
        if tir_percent >= 90:
            breakdown.append({"label": "TIR ≥ 90%", "points": 25})
            total += 25
        elif tir_percent >= 80:
            breakdown.append({"label": "TIR ≥ 80%", "points": 15})
            total += 15

    settings = GlobalSettings.query.first()
    if settings and settings.streak_started_at:
        ts = settings.streak_started_at
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        streak_intervals = max(0, int((datetime.now(UTC) - ts).total_seconds() // 900))
        if streak_intervals:
            breakdown.append({
                "label": "Streak-Meilensteine",
                "points": streak_intervals,
                "count": streak_intervals,
            })
            total += streak_intervals

    if settings:
        best = settings.best_streak_hours
        if settings.streak_started_at:
            ts = settings.streak_started_at
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
            current = max(0, int((datetime.now(UTC) - ts).total_seconds() // 900))
            if current > 0 and current > best:
                breakdown.append({"label": "Neuer Rekord!", "points": 20})
                total += 20

    return {
        "total": total,
        "level": total // 100 + 1,
        "progress": total % 100,
        "breakdown": breakdown,
    }


@dashboard_bp.route("/stats", methods=["GET"])
def stats() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    start = request.args.get("start")
    end = request.args.get("end")

    if start and end:
        try:
            start_dt = parse_iso_datetime(start)
            end_dt = parse_iso_datetime(end)
        except ValueError:
            return jsonify({"error": "invalid date format"}), HTTPStatus.BAD_REQUEST

        readings = (
            GlucoseReading.query
            .filter(GlucoseReading.timestamp >= start_dt)
            .filter(GlucoseReading.timestamp <= end_dt)
            .order_by(GlucoseReading.timestamp.asc())
            .all()
        )
    else:
        since = datetime.now(UTC) - timedelta(hours=24)
        readings = (
            GlucoseReading.query
            .filter(GlucoseReading.timestamp >= since)
            .order_by(GlucoseReading.timestamp.asc())
            .all()
        )

    values = [r.sgv for r in readings if r.sgv is not None]
    data: dict[str, Any] = compute_glucose_stats(values)

    if values:
        streak_hours = 0
        best_streak_hours = 0
        best_streak_achieved_at = None
        settings = GlobalSettings.query.first()
        if settings:
            if settings.streak_started_at:
                ts = settings.streak_started_at
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=UTC)
                streak_hours = max(0, int((datetime.now(UTC) - ts).total_seconds() // 900))
            best_streak_hours = settings.best_streak_hours
            if settings.best_streak_achieved_at:
                bts = settings.best_streak_achieved_at
                if bts.tzinfo is None:
                    bts = bts.replace(tzinfo=UTC)
                best_streak_achieved_at = bts.isoformat()

        streak_started_at_iso = None
        if settings and settings.streak_started_at:
            sts = settings.streak_started_at
            if sts.tzinfo is None:
                sts = sts.replace(tzinfo=UTC)
            streak_started_at_iso = sts.isoformat()

        data["streak_hours"] = streak_hours
        data["streak_started_at"] = streak_started_at_iso
        data["best_streak_hours"] = best_streak_hours
        data["best_streak_achieved_at"] = best_streak_achieved_at

    from datetime import date as date_cls

    from bgmon_api.extensions import db
    from bgmon_api.models import User, UserRole

    today_start = datetime.combine(date_cls.today(), datetime.min.time()).replace(tzinfo=UTC)
    today_values = [r.sgv for r in readings if r.timestamp >= today_start]

    patient = db.session.execute(
        db.select(User).where(User.role == UserRole.PATIENT).limit(1)
    ).scalar_one_or_none()

    today_tir = None
    if patient and today_values:
        threshold = db.session.execute(
            db.select(Threshold).where(Threshold.user_id == patient.id)
        ).scalar_one_or_none()
        t_low = int(threshold.low) if threshold else 70
        t_high = int(threshold.high) if threshold else 180
        in_range = sum(1 for v in today_values if t_low <= v <= t_high)
        today_tir = round(in_range / len(today_values) * 100, 1)
        data["daily_score"] = _calculate_daily_score(
            patient.id, t_low, t_high, today_values, today_tir
        )
        data["weekly_scores"] = _calculate_weekly_scores(patient.id, t_low, t_high)
        data["achievements"] = _calculate_achievements(patient.id, t_low, t_high)

    from bgmon_api.services.insulin_stock import compute_status

    data["insulin_stock"] = compute_status()

    return jsonify(data)


@dashboard_bp.route("/thresholds", methods=["GET"])
def get_thresholds() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    threshold = Threshold.query.filter_by(user_id=user.id).first()
    if not threshold:
        return jsonify({
            "critical_low": 54,
            "low": 70,
            "high": 180,
            "critical_high": 250,
            "no_data_after_minutes": 15,
        })

    return jsonify(threshold.to_dict())


def _analyze_streaks(low: int, high: int) -> tuple[datetime | None, int, datetime | None]:
    """Derive streak state from reading history.

    Returns (current_streak_start, longest_quarters, record_achieved_at).
    Out-of-range readings AND data gaps exceeding ``max_gap_seconds`` reset the
    counter, so the result reflects actual continuous in-range time only.
    ``record_achieved_at`` is the moment the longest run first reached
    ``longest_quarters`` quarter-hours — i.e. when the record was set.
    """
    from bgmon_api.extensions import db

    max_gap_seconds = 900  # >15 min between readings ⇒ treat as a streak break

    readings = (
        db.session.execute(
            db.select(GlucoseReading)
            .order_by(GlucoseReading.timestamp.desc())
            .limit(5000)
        )
        .scalars()
        .all()
    )
    readings = list(reversed(readings))  # restore ascending order for streak logic
    if not readings:
        return None, 0, None

    from_zone = ZoneInfo("UTC")
    parsed: list[tuple[float, datetime]] = []
    for r in readings:
        if r.sgv is None or not r.timestamp:
            continue
        ts = (
            r.timestamp
            if isinstance(r.timestamp, datetime)
            else parse_iso_datetime(r.timestamp)
        )
        if ts is not None and ts.tzinfo is None:
            ts = ts.replace(tzinfo=from_zone)
        if ts is not None:
            parsed.append((r.sgv, ts.astimezone(from_zone)))

    if not parsed:
        return None, 0, None

    in_range_start: datetime | None = None
    last_oor: datetime | None = None
    longest_q = 0
    record_achieved_at: datetime | None = None
    last_ts: datetime | None = None

    for sgv, ts in parsed:
        gap_broken = (
            last_ts is not None and (ts - last_ts).total_seconds() > max_gap_seconds
        )
        if low <= sgv <= high:
            if in_range_start is None or gap_broken:
                in_range_start = ts
        else:
            last_oor = ts
            if in_range_start is not None:
                run_q = max(0, int((ts - in_range_start).total_seconds() // 900))
                if run_q > longest_q:
                    longest_q = run_q
                    record_achieved_at = in_range_start + timedelta(seconds=run_q * 900)
                in_range_start = None
        last_ts = ts

    if in_range_start is not None:
        latest_ts = parsed[-1][1]
        run_q = max(0, int((latest_ts - in_range_start).total_seconds() // 900))
        if run_q > longest_q:
            longest_q = run_q
            record_achieved_at = in_range_start + timedelta(seconds=run_q * 900)

    if in_range_start is None:
        current_streak_start: datetime | None = None
    elif last_oor is None:
        current_streak_start = in_range_start
    else:
        current_streak_start = last_oor

    return current_streak_start, longest_q, record_achieved_at


def check_and_log_streak() -> None:
    """Recalculate streak from history, update best-ever tracker, log milestones."""
    from bgmon_api.extensions import db
    from bgmon_api.models import LogEntry, LogEntryType, User, UserRole

    patient = User.query.filter_by(role=UserRole.PATIENT).first()
    if not patient:
        return

    threshold = db.session.execute(
        db.select(Threshold).where(Threshold.user_id == patient.id)
    ).scalar_one_or_none()
    if not threshold:
        return
    low = int(threshold.low)
    high = int(threshold.high)

    settings = GlobalSettings.query.first()
    if not settings:
        return

    current_streak_start, longest_q, record_achieved_at = _analyze_streaks(low, high)

    settings.streak_started_at = current_streak_start

    if longest_q > settings.best_streak_hours and record_achieved_at is not None:
        settings.best_streak_hours = longest_q
        settings.best_streak_achieved_at = record_achieved_at
        with transactional_session():
            pass  # commit handled by context manager

        note = f"Neuer Rekord-Streak: {longest_q * 15} Min. im grünen Bereich!"
        entry = LogEntry()
        entry.user_id = patient.id
        entry.entry_type = LogEntryType.SUCCESS
        entry.value = 0
        entry.unit = ""
        entry.notes = note
        with transactional_session():
            db.session.add(entry)
    else:
        with transactional_session():
            pass  # commit handled by context manager


def check_and_log_badges() -> None:
    """Check achievements and log a note for each newly earned badge."""
    from bgmon_api.extensions import db
    from bgmon_api.models import LogEntry, LogEntryType, Threshold, User, UserRole

    patient = User.query.filter_by(role=UserRole.PATIENT).first()
    if not patient:
        return

    threshold = db.session.execute(
        db.select(Threshold).where(Threshold.user_id == patient.id)
    ).scalar_one_or_none()
    if not threshold:
        return
    low = int(threshold.low)
    high = int(threshold.high)

    achievements = _calculate_achievements(patient.id, low, high)

    for badge in achievements:
        if not badge["unlocked"]:
            continue

        existing = LogEntry.query.filter(
            LogEntry.user_id == patient.id,
            LogEntry.entry_type == LogEntryType.SUCCESS,
            LogEntry.notes == f"Badge freigeschaltet: {badge['name']} ({badge['icon']})",
        ).first()
        if existing is not None:
            continue

        note = f"Badge freigeschaltet: {badge['name']} ({badge['icon']})"
        entry = LogEntry()
        entry.user_id = patient.id
        entry.entry_type = LogEntryType.SUCCESS
        entry.value = 0
        entry.unit = ""
        entry.notes = note
        with transactional_session():
            db.session.add(entry)


def _number_or_zero(value: Any) -> float:
    """Coerce a JSON value to a float, treating missing/null/""/junk as 0.

    ``data.get(key, 0)`` only defaults when the key is missing; a cleared
    frontend field sends ``null`` and ``None > 0`` raised TypeError -> HTTP 500
    in predict/simulate (bgmon 14.12.2026).
    """
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip() or 0)
        except ValueError:
            return 0.0
    return 0.0


@dashboard_bp.route("/predict/simulate", methods=["POST"])
def predict_simulate() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    data = request.get_json(silent=True) or {}
    carbs_ke = _number_or_zero(data.get("carbs_ke"))
    insulin_units = _number_or_zero(data.get("insulin_units"))

    patient = User.query.filter_by(role=UserRole.PATIENT).first()
    if not patient:
        return jsonify({"error": "no_patient"}), HTTPStatus.NOT_FOUND

    now = datetime.now(UTC)
    glucose_readings = (
        GlucoseReading.query
        .filter(GlucoseReading.timestamp >= now - timedelta(hours=6))
        .order_by(GlucoseReading.timestamp.asc())
        .all()
    )

    log_window_start = now - timedelta(hours=4)
    log_entries: list[LogEntry] = list(
        LogEntry.query
        .filter_by(user_id=patient.id)
        .filter(LogEntry.created_at >= log_window_start)
        .order_by(LogEntry.created_at.asc())
        .all()
    )

    from bgmon_api.models import LogEntryType  # noqa: PLC0415

    if carbs_ke > 0:
        fake_carbs = LogEntry()
        fake_carbs.user_id = patient.id
        fake_carbs.entry_type = LogEntryType.CARBS
        fake_carbs.value = float(carbs_ke)
        fake_carbs.unit = "KE"
        fake_carbs.created_at = now
        log_entries.append(fake_carbs)

    if insulin_units > 0:
        fake_insulin = LogEntry()
        fake_insulin.user_id = patient.id
        fake_insulin.entry_type = LogEntryType.INSULIN
        fake_insulin.value = float(insulin_units)
        fake_insulin.unit = "U"
        fake_insulin.created_at = now
        log_entries.append(fake_insulin)

    basal_rate = (
        BasalRateHistory.query
        .filter_by(user_id=patient.id)
        .order_by(BasalRateHistory.changed_at.desc())
        .first()
    )

    global_settings = GlobalSettings.query.first()

    from bgmon_api.services.feature_builder import FeatureContext
    from bgmon_api.services.predictor import (
        ReadyOutcome,
        predict,
    )

    context = FeatureContext(
        glucose_readings=glucose_readings,
        log_entries=log_entries,
        basal_rate=basal_rate,
        global_settings=global_settings,
        reference_time=now,
    )

    results: dict[str, dict] = {}
    for horizon in Config.ml_horizons():
        outcome = predict(user_id=patient.id, feature_context=context, horizon_minutes=horizon)
        match outcome:
            case ReadyOutcome():
                points = (
                    PredictionPoint.query
                    .filter_by(run_id=outcome.run_id)
                    .order_by(PredictionPoint.timestamp)
                    .all()
                )
                results[str(horizon)] = {
                    "status": "ready",
                    "points": [
                        {
                            "timestamp": pt.timestamp.isoformat() if pt.timestamp else None,
                            "predicted_sgv": pt.predicted_sgv,
                            "lower_bound": pt.lower_bound,
                            "upper_bound": pt.upper_bound,
                        }
                        for pt in points
                    ],
                }
            case _:
                results[str(horizon)] = {"status": outcome.kind, "reason": outcome.reason}

    return jsonify(results)


@dashboard_bp.route("/predictions/history", methods=["GET"])
def prediction_history() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    """Return historical prediction points for visual comparison.

    Query params:
        horizon (int): forecast horizon in minutes (default: 30).
        hours (int): how many hours back to fetch (default: 6).

    Returns an array of {timestamp, predicted_sgv} ordered by timestamp.
    """
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    patient = User.query.filter_by(role=UserRole.PATIENT).first()
    if not patient:
        return jsonify([])

    try:
        horizon = int(request.args.get("horizon", "30"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_horizon"}), HTTPStatus.BAD_REQUEST

    try:
        hours = int(request.args.get("hours", "6"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_hours"}), HTTPStatus.BAD_REQUEST

    since = datetime.now(UTC) - timedelta(hours=hours)

    from sqlalchemy.sql import func  # noqa: PLC0415

    from bgmon_api.extensions import db  # noqa: PLC0415

    # Deduplicate overlapping runs: keep only the latest prediction per timestamp.
    # Prediction runs overlap in time — without dedup, the chart line zigzags
    # between different runs' values at the same timestamp.
    latest_per_ts = (
        db.session.query(
            PredictionPoint.timestamp,
            func.max(PredictionPoint.run_id).label("max_run_id"),
        )
        .join(PredictionRun, PredictionPoint.run_id == PredictionRun.id)
        .filter(PredictionRun.horizon_minutes == horizon)
        .filter(PredictionRun.user_id == patient.id)
        .filter(PredictionPoint.timestamp >= since)
        .filter(PredictionPoint.predicted_sgv > 0)
        .group_by(PredictionPoint.timestamp)
        .subquery()
    )

    points = (
        PredictionPoint.query
        .join(
            latest_per_ts,
            db.and_(
                PredictionPoint.timestamp == latest_per_ts.c.timestamp,
                PredictionPoint.run_id == latest_per_ts.c.max_run_id,
            ),
        )
        .order_by(PredictionPoint.timestamp.asc())
        .with_entities(
            PredictionPoint.timestamp,
            PredictionPoint.predicted_sgv,
        )
        .all()
    )

    return jsonify([
        {
            "timestamp": p.timestamp.isoformat() if p.timestamp else None,
            "predicted_sgv": p.predicted_sgv,
        }
        for p in points
    ])


@dashboard_bp.route("/smart-alerts", methods=["GET"])
def smart_alerts() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    patient = User.query.filter_by(role=UserRole.PATIENT).first()
    if not patient:
        return jsonify({"alerts": []})

    from bgmon_api.services.smart_alerts import COOLDOWN_FIELDS
    settings = GlobalSettings.query.first()
    now = datetime.now(UTC)
    max_cooldown = max(
        (getattr(settings, field) for field in COOLDOWN_FIELDS.values()),
        default=30,
    )
    cutoff = now - timedelta(minutes=max_cooldown)

    entries = (
        LogEntry.query
        .filter(
            LogEntry.user_id == patient.id,
            LogEntry.entry_type == LogEntryType.NOTE,
            LogEntry.notes.like("%SmartAlert:%"),
            LogEntry.created_at >= cutoff,
        )
        .order_by(LogEntry.created_at.desc())
        .all()
    )

    alerts = []
    for e in entries:
        # Stored format: "SmartAlert:{id}: {title}. Empfehlung: {text} ({details})".
        # The id follows "SmartAlert:" directly, so split on that prefix — not on
        # the first ": ", which sits between the id and the title.
        prefix = "SmartAlert:"
        if not e.notes or not e.notes.startswith(prefix):
            continue
        alert_id, separator, body = e.notes[len(prefix):].lstrip().partition(": ")
        if not separator or not body:
            continue
        cooldown_field = COOLDOWN_FIELDS.get(alert_id)
        cooldown = getattr(settings, cooldown_field) if cooldown_field and settings else 30
        if not e.created_at or e.created_at < now - timedelta(minutes=cooldown):
            continue
        title = body.split(". Empfehlung: ")[0]
        recommendation = ""
        if ". Empfehlung: " in body:
            recommendation = body.split(". Empfehlung: ", 1)[1]
            # Drop the trailing "(details)" group only — recommendation texts may
            # contain their own parentheses, e.g. "(Leber)".
            if recommendation.endswith(")") and " (" in recommendation:
                recommendation = recommendation.rsplit(" (", 1)[0]

        icons = {
            "postprandial_spike": "🚀",
            "hypo_rebound": "🔄",
            "insulin_stacking": "💉",
            "dawn_phenomenon": "🌅",
            "bouncing": "🎢",
            "combined_overdose": "💉",
            "insulin_low_stock": "📦",
            "basal_low_stock": "🧴",
            "sensor_low_stock": "📡",
            "needle_low_stock": "🧷",
        }
        alerts.append({
            "id": alert_id,
            "title": title,
            "recommendation": recommendation,
            "icon": icons.get(alert_id, "⚠️"),
            "created_at": e.created_at.isoformat() if e.created_at else None,
        })

    # Compression warnings use the same cooldown semantics as smart alerts.
    compression_cutoff = datetime.now(UTC) - timedelta(
        minutes=getattr(settings, "compression_cooldown_minutes", 60)
    )
    compression_note = (
        LogEntry.query
        .filter(
            LogEntry.user_id == patient.id,
            LogEntry.entry_type == LogEntryType.NOTE,
            LogEntry.notes.like("%Kompressionstiefwert erkannt%"),
            LogEntry.created_at >= compression_cutoff,
        )
        .order_by(LogEntry.created_at.desc())
        .first()
    )
    if compression_note:
        alerts.append({
            "id": "compression_low",
            "title": "Kompressionstiefwert erkannt",
            "recommendation": "Sensorposition prüfen.",
            "icon": "⚠️",
            "created_at": compression_note.created_at.isoformat(),
        })

    return jsonify({"alerts": alerts})

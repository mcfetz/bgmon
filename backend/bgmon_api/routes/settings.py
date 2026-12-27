"""Global and user settings management."""

import contextlib
import logging
import threading
from datetime import UTC, datetime
from http import HTTPStatus

from flask import Blueprint, jsonify, request
from flask import Response as FlaskResponse

from bgmon_api.auth_utils import get_current_user
from bgmon_api.config import Config
from bgmon_api.extensions import db
from bgmon_api.models import GlobalSettings, Threshold, User, UserRole
from bgmon_api.utils import transactional_session

settings_bp = Blueprint("settings", __name__, url_prefix="/api/settings")
logger = logging.getLogger(__name__)

# ── valid dashboard tile IDs ──────────────────────────────────────────────

VALID_DASHBOARD_SECTION_TILES = frozenset({"graph", "logbook"})
VALID_DASHBOARD_STAT_TILES = frozenset(
    {
        "daily-score",
        "prediction",
        "tir",
        "streak",
        "min-mean-max",
        "badges",
        "gmi",
        "readings",
        "insulin-stock",
    }
)
VALID_DASHBOARD_TILES = VALID_DASHBOARD_SECTION_TILES | VALID_DASHBOARD_STAT_TILES
LEGACY_STATS_TILE = "stats"


def _expand_legacy_dashboard_tiles(tiles: list[str] | None) -> list[str] | None:
    if tiles is None or LEGACY_STATS_TILE not in tiles:
        return tiles

    expanded_tiles = [tile for tile in tiles if tile != LEGACY_STATS_TILE]
    return expanded_tiles + [
        tile for tile in sorted(VALID_DASHBOARD_STAT_TILES) if tile not in expanded_tiles
    ]

# ── async ML job tracking ────────────────────────────────────────────────

def _ml_jobs_path() -> str:
    from bgmon_api.config import Config
    return f"{Config.model_dir()}/ml-jobs.json"


# The job file has two independent writers (the worker thread patching progress
# and request threads starting/inspecting jobs) plus one reader per poll. Two
# invariants matter, and breaking either one surfaces to the user as a job that
# "vanishes" mid-run, i.e. a 404 on an id the client is still polling:
#
#   * a reader must never observe a half-written file, so writes go through a
#     temp file plus os.replace (atomic on POSIX)
#   * a read-modify-write cycle must not write back a snapshot taken before
#     another cycle's write, or it silently drops that job's record
#
# Reads alone need no lock: with atomic writes they always see a complete file.
_JOB_FILE_LOCK = threading.Lock()


def _load_jobs() -> dict[str, dict]:
    """Read the job file.

    Retries once, because a concurrently running older process may still be
    writing the file non-atomically and leave a torn read behind.
    """
    import json as _j
    for attempt in (1, 2):
        try:
            with open(_ml_jobs_path()) as _f:
                return _j.load(_f)
        except FileNotFoundError:
            return {}
        except ValueError:
            if attempt == 2:
                # Genuinely corrupt, not a torn read. Raising keeps the file
                # intact for inspection; returning {} would report "no jobs"
                # and let the next write erase the whole history.
                logger.exception("ML job file is not valid JSON")
                raise
    return {}


def _save_jobs(jobs: dict[str, dict]) -> None:
    """Write the job file atomically, so no reader sees a partial file."""
    import json as _j
    import os
    import tempfile

    path = _ml_jobs_path()
    fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".ml-jobs-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as _f:
            _j.dump(jobs, _f)
            _f.flush()
            os.fsync(_f.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_path)
        raise


def _get_job(job_id: str) -> dict | None:
    return _load_jobs().get(job_id)


def _put_job(job_id: str, data: dict) -> None:
    with _JOB_FILE_LOCK:
        jobs = _load_jobs()
        jobs[job_id] = data
        _save_jobs(jobs)


def _patch_job(job_id: str, **fields: object) -> None:
    """Merge fields into an existing job record, keeping the untouched ones."""
    with _JOB_FILE_LOCK:
        jobs = _load_jobs()
        jobs[job_id] = {**jobs.get(job_id, {}), **fields}
        _save_jobs(jobs)


def _last_completed_duration(kind: str) -> float | None:
    """Duration of the slowest completed run of ``kind`` so far.

    Training and evaluation jobs share one job file, so they must not read
    each other's durations: a model training run is no estimate for an
    evaluation run.
    """
    durations = [
        j["duration_s"]
        for j in _load_jobs().values()
        if j.get("kind") == kind
        and j.get("status") == "completed"
        and isinstance(j.get("duration_s"), (int, float))
    ]
    return float(max(durations)) if durations else None


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _elapsed_since(started_at: object) -> int | None:
    """Whole seconds since an ISO timestamp, or None when it is unusable."""
    if not isinstance(started_at, str):
        return None
    try:
        started = datetime.fromisoformat(started_at)
    except ValueError:
        return None
    if started.tzinfo is None:
        started = started.replace(tzinfo=UTC)
    delta = datetime.now(UTC) - started
    return max(0, int(delta.total_seconds()))


def _job_response(job: dict) -> dict:
    """Refresh the elapsed time of a still-running job on read.

    Stages without their own heartbeat (reading the training data, loading
    the evaluation runs) would otherwise report a frozen clock.
    """
    if job.get("status") != "running":
        return job
    elapsed = _elapsed_since(job.get("started_at"))
    if elapsed is None:
        return job
    return {**job, "elapsed_s": elapsed}


# Background threads die with the worker process; a running job whose
# started_at is missing or older than this is a zombie and gets failed.
_ML_JOB_TIMEOUT_S = 29 * 60

# Rough allowance for publishing the model and writing the logbook entry,
# appended to the measured per-horizon ETA so it never promises zero.
_ML_TRAIN_TAIL_S = 5.0

# Same idea for the evaluation job: building the aggregate summaries after
# the per-run loop is not measured separately.
_ML_EVAL_TAIL_S = 1.0


def _stale_running_job(job: dict) -> bool:
    """Return True when a 'running' job is a leftover and must be failed.

    Only meaningful for jobs in status 'running'; anything else returns False.
    """
    if job.get("status") != "running":
        return False
    raw = job.get("started_at")
    if not raw:
        return True
    try:
        started = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return True
    if started.tzinfo is None:
        started = started.replace(tzinfo=UTC)
    return (datetime.now(UTC) - started).total_seconds() > _ML_JOB_TIMEOUT_S


def _mark_aborted(job: dict) -> dict:
    """Transition a stale 'running' job to failed, naming the right job kind."""
    label = "Evaluation" if job.get("kind") == "evaluate" else "Training"
    return {**job, "status": "failed", "error": f"{label} abgebrochen (Zeitüberschreitung)"}


def _resolve_job(job_id: str) -> dict | None:
    """Return the job with stale 'running' entries transitioned to failed."""
    with _JOB_FILE_LOCK:
        jobs = _load_jobs()
        job = jobs.get(job_id)
        if job is None or job.get("status") != "running":
            return job
        if _stale_running_job(job):
            job = _mark_aborted(job)
            jobs[job_id] = job
            _save_jobs(jobs)
        return job


def _has_running_job() -> bool:
    """True when a *live* background job is currently running.

    Stale 'running' leftovers (missing/expired started_at) are ignored —
    they are zombies from killed workers and must not block new runs.
    """
    return any(
        j.get("status") == "running" and not _stale_running_job(j)
        for j in _load_jobs().values()
    )


def _fail_stale_jobs() -> None:
    """Mark leftover 'running' jobs as failed (killed workers/restarts)."""
    with _JOB_FILE_LOCK:
        jobs = _load_jobs()
        changed = False
        for job_id, job in jobs.items():
            if job.get("status") == "running" and _stale_running_job(job):
                jobs[job_id] = _mark_aborted(job)
                changed = True
        if changed:
            _save_jobs(jobs)


@settings_bp.route("/preferences", methods=["GET"])
def get_preferences() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]
    return jsonify({
        "snooze_default_minutes": user.snooze_default_minutes,
        "color_mode": user.color_mode,
        "color_bg_light": user.color_bg_light,
        "color_primary_light": user.color_primary_light,
        "color_bg_dark": user.color_bg_dark,
        "color_primary_dark": user.color_primary_dark,
        "dashboard_tiles": _expand_legacy_dashboard_tiles(user.dashboard_tiles),
    })


@settings_bp.route("/preferences", methods=["PUT"])
def update_preferences() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]
    data = request.get_json(silent=True) or {}
    if "snooze_default_minutes" in data:
        user.snooze_default_minutes = int(data["snooze_default_minutes"])
    if "color_mode" in data:
        mode = data["color_mode"]
        if mode in ("auto", "light", "dark"):
            user.color_mode = mode
    if "color_bg" in data:
        user.color_bg_light = data["color_bg"] or None
    if "color_primary" in data:
        user.color_primary_light = data["color_primary"] or None
    if "color_bg_light" in data:
        user.color_bg_light = data["color_bg_light"] or None
    if "color_primary_light" in data:
        user.color_primary_light = data["color_primary_light"] or None
    if "color_bg_dark" in data:
        user.color_bg_dark = data["color_bg_dark"] or None
    if "color_primary_dark" in data:
        user.color_primary_dark = data["color_primary_dark"] or None
    if "dashboard_tiles" in data:
        tiles = data["dashboard_tiles"]
        if tiles is None:
            user.dashboard_tiles = None
        elif isinstance(tiles, list):
            if any(not isinstance(t, str) for t in tiles):
                return (
                    jsonify({"error": "dashboard_tiles must be a list of strings"}),
                    HTTPStatus.BAD_REQUEST,
                )
            expanded_tiles = _expand_legacy_dashboard_tiles(tiles)
            assert expanded_tiles is not None
            invalid = [t for t in expanded_tiles if t not in VALID_DASHBOARD_TILES]
            if invalid:
                return (
                    jsonify({"error": f"invalid dashboard_tiles: {invalid}"}),
                    HTTPStatus.BAD_REQUEST,
                )
            if len(expanded_tiles) != len(set(expanded_tiles)):
                return (
                    jsonify({"error": "dashboard_tiles contains duplicate values"}),
                    HTTPStatus.BAD_REQUEST,
                )
            user.dashboard_tiles = expanded_tiles
        else:
            return (
                jsonify({"error": "dashboard_tiles must be a list or null"}),
                HTTPStatus.BAD_REQUEST,
            )
    with transactional_session():
        pass
    return jsonify({
        "snooze_default_minutes": user.snooze_default_minutes,
        "color_mode": user.color_mode,
        "color_bg_light": user.color_bg_light,
        "color_primary_light": user.color_primary_light,
        "color_bg_dark": user.color_bg_dark,
        "color_primary_dark": user.color_primary_dark,
        "dashboard_tiles": _expand_legacy_dashboard_tiles(user.dashboard_tiles),
    })
@settings_bp.route("/libre/reload-history", methods=["POST"])
def reload_libre_history() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]
    if user.role == UserRole.PATIENT:
        return jsonify({"error": "forbidden"}), HTTPStatus.FORBIDDEN

    from bgmon_api.services.libre_fetcher import fetch_and_store

    try:
        fetch_and_store(fetch_history=True)
        return jsonify({"message": "Historische Daten erfolgreich geladen"})
    except Exception:
        logger.exception("Reloading LibreLinkUp history failed")
        return (
            jsonify({"error": "Historische Daten konnten nicht geladen werden"}),
            HTTPStatus.INTERNAL_SERVER_ERROR,
        )


@settings_bp.route("/global", methods=["GET"])
def get_global_settings() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    settings = GlobalSettings.query.first()
    if not settings:
        settings = GlobalSettings(insulin_action_hours=4.0)
        with transactional_session():
            db.session.add(settings)

    return jsonify(settings.to_dict())


@settings_bp.route("/global", methods=["POST"])
def update_global_settings() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]
    if user.role == UserRole.PATIENT:
        return jsonify({"error": "forbidden"}), HTTPStatus.FORBIDDEN

    data = request.get_json(silent=True) or {}
    insulin_hours = data.get("insulin_action_hours")
    correction_factor = data.get("correction_factor")
    compression_low_enabled = data.get("compression_low_enabled")
    compression_low_confidence_threshold = data.get("compression_low_confidence_threshold")
    insulin_stock = data.get("insulin_stock")
    basal_stock = data.get("basal_stock")
    needle_stock = data.get("needle_stock")
    sensor_stock = data.get("sensor_stock")
    smart_alert_int_fields = {
        "compression_cooldown_minutes": (1, 1440),
        "postprandial_spike_cooldown_minutes": (1, 1440),
        "hypo_rebound_cooldown_minutes": (1, 1440),
        "insulin_stacking_cooldown_minutes": (1, 1440),
        "dawn_phenomenon_cooldown_minutes": (1, 1440),
        "bounce_cycle_cooldown_minutes": (1, 1440),
        "combined_overdose_cooldown_minutes": (1, 1440),
        "combined_overdose_crash_threshold_mgdl": (40, 150),
        "combined_overdose_fall_rate_mgdl_per_5min": (1, 100),
        "rebound_max_onset_minutes": (5, 120),
        "rebound_slope_window_minutes": (10, 60),
        "rebound_rise_floor_mgdl": (30, 200),
        "rebound_max_age_after_low_minutes": (30, 240),
        "insulin_low_stock_cooldown_minutes": (1, 10080),
        "basal_low_stock_cooldown_minutes": (1, 10080),
        "low_stock_days": (1, 365),
    }
    smart_alert_float_fields = {
        "combined_overdose_crash_window_hours": (1.0, 12.0),
        "combined_overdose_iob_warning_threshold": (0.1, 20.0),
        "combined_overdose_meal_age_hours": (0.1, 12.0),
        "rebound_slope_threshold_mgdl_per_min": (0.5, 5.0),
    }
    smart_alert_bool_fields = {
        "rebound_require_no_carbs",
        "rebound_slope_enabled",
        "rebound_alert_with_carbs",
    }

    if insulin_hours is not None and (
        not isinstance(insulin_hours, (int, float)) or insulin_hours <= 0
    ):
        return (
            jsonify({"error": "insulin_action_hours must be positive number"}),
            HTTPStatus.BAD_REQUEST,
        )

    if correction_factor is not None and (
        not isinstance(correction_factor, (int, float)) or correction_factor <= 0
    ):
        return (
            jsonify({"error": "correction_factor must be positive number"}),
            HTTPStatus.BAD_REQUEST,
        )

    if insulin_stock is not None and (
        isinstance(insulin_stock, bool)
        or not isinstance(insulin_stock, (int, float))
        or insulin_stock < 0
    ):
        return (
            jsonify({"error": "insulin_stock must be positive number or null"}),
            HTTPStatus.BAD_REQUEST,
        )

    if basal_stock is not None and (
        isinstance(basal_stock, bool)
        or not isinstance(basal_stock, (int, float))
        or basal_stock < 0
    ):
        return (
            jsonify({"error": "basal_stock must be positive number or null"}),
            HTTPStatus.BAD_REQUEST,
        )

    if needle_stock is not None and (
        isinstance(needle_stock, bool)
        or not isinstance(needle_stock, int)
        or needle_stock < 0
    ):
        return (
            jsonify({"error": "needle_stock must be non-negative integer or null"}),
            HTTPStatus.BAD_REQUEST,
        )

    if sensor_stock is not None and (
        isinstance(sensor_stock, bool)
        or not isinstance(sensor_stock, int)
        or sensor_stock < 0
    ):
        return (
            jsonify({"error": "sensor_stock must be non-negative integer or null"}),
            HTTPStatus.BAD_REQUEST,
        )

    if compression_low_confidence_threshold is not None and (
        not isinstance(compression_low_confidence_threshold, int)
        or compression_low_confidence_threshold < 0
        or compression_low_confidence_threshold > 100
    ):
        return (
            jsonify({"error": "compression_low_confidence_threshold must be int 0-100"}),
            HTTPStatus.BAD_REQUEST,
        )

    for field, (minimum, maximum) in smart_alert_int_fields.items():
        value = data.get(field)
        if value is not None and (
            not isinstance(value, int) or isinstance(value, bool)
            or value < minimum or value > maximum
        ):
            return (
                jsonify({"error": f"{field} must be an integer from {minimum} to {maximum}"}),
                HTTPStatus.BAD_REQUEST,
            )

    for field, (minimum, maximum) in smart_alert_float_fields.items():
        value = data.get(field)
        if value is not None and (
            not isinstance(value, (int, float)) or isinstance(value, bool)
            or value < minimum or value > maximum
        ):
            return (
                jsonify({"error": f"{field} must be a number from {minimum} to {maximum}"}),
                HTTPStatus.BAD_REQUEST,
            )

    for field in smart_alert_bool_fields:
        value = data.get(field)
        if value is not None and not isinstance(value, bool):
            return (
                jsonify({"error": f"{field} must be boolean"}),
                HTTPStatus.BAD_REQUEST,
            )

    settings = GlobalSettings.query.first()
    if not settings:
        settings = GlobalSettings()
        db.session.add(settings)

    if insulin_hours is not None:
        settings.insulin_action_hours = float(insulin_hours)

    if correction_factor is not None:
        settings.correction_factor = float(correction_factor)

    if compression_low_enabled is not None:
        settings.compression_low_enabled = bool(compression_low_enabled)

    if compression_low_confidence_threshold is not None:
        settings.compression_low_confidence_threshold = int(compression_low_confidence_threshold)

    # A stock field only starts a new counting period when its value actually
    # changes. Re-saving the form must not hand back inventory that was
    # already consumed.
    if "insulin_stock" in data:
        value = float(data["insulin_stock"]) if data["insulin_stock"] is not None else None
        if value != settings.insulin_stock:
            settings.insulin_stock = value
            settings.insulin_stock_set_at = datetime.now(UTC) if value is not None else None

    if "basal_stock" in data:
        value = float(data["basal_stock"]) if data["basal_stock"] is not None else None
        if value != settings.basal_stock:
            settings.basal_stock = value
            settings.basal_stock_set_at = datetime.now(UTC) if value is not None else None
    if "needle_stock" in data:
        value = int(data["needle_stock"]) if data["needle_stock"] is not None else None
        if value != settings.needle_stock:
            settings.needle_stock = value
            settings.needle_stock_set_at = datetime.now(UTC) if value is not None else None
    if "sensor_stock" in data:
        value = int(data["sensor_stock"]) if data["sensor_stock"] is not None else None
        if value != settings.sensor_stock:
            settings.sensor_stock = value
            settings.sensor_stock_set_at = datetime.now(UTC) if value is not None else None

    for field in smart_alert_int_fields | smart_alert_float_fields:
        if data.get(field) is not None:
            setattr(settings, field, data[field])
    for field in smart_alert_bool_fields:
        if data.get(field) is not None:
            setattr(settings, field, data[field])

    with transactional_session():
        pass  # commit handled by context manager
    return jsonify(settings.to_dict())


@settings_bp.route("/thresholds", methods=["GET"])
def get_thresholds() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    threshold = Threshold.query.filter_by(user_id=user.id).first()
    if not threshold:
        threshold = Threshold(
            user_id=user.id,
            critical_low=54.0,
            low=70.0,
            high=180.0,
            critical_high=250.0,
        )
        with transactional_session():
            db.session.add(threshold)

    return jsonify(threshold.to_dict())


@settings_bp.route("/thresholds", methods=["POST"])
def update_thresholds() -> FlaskResponse | tuple[FlaskResponse, int]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    data = request.get_json(silent=True) or {}

    threshold = Threshold.query.filter_by(user_id=user.id).first()
    if not threshold:
        threshold = Threshold(user_id=user.id)
        db.session.add(threshold)
        db.session.flush()

    for field in ["critical_low", "low", "high", "critical_high"]:
        if field in data:
            val = data[field]
            if not isinstance(val, (int, float)):
                return jsonify({"error": f"{field} must be number"}), HTTPStatus.BAD_REQUEST
            setattr(threshold, field, float(val))

    if "no_data_after_minutes" in data:
        val = data["no_data_after_minutes"]
        if isinstance(val, bool) or not isinstance(val, int) or val < 1 or val > 1440:
            return (
                jsonify({"error": "no_data_after_minutes must be int 1-1440"}),
                HTTPStatus.BAD_REQUEST,
            )
        threshold.no_data_after_minutes = int(val)

    if "basal_reminder_time" in data:
        val = data["basal_reminder_time"]
        if val in (None, ""):
            threshold.basal_reminder_time = None
        elif (
            not isinstance(val, str)
            or len(val) != 5
            or val[2] != ":"
            or not val[:2].isdigit()
            or not val[3:].isdigit()
            or int(val[:2]) > 23
            or int(val[3:]) > 59
        ):
            return (
                jsonify({"error": "basal_reminder_time must be HH:MM or null"}),
                HTTPStatus.BAD_REQUEST,
            )
        else:
            threshold.basal_reminder_time = val

    if threshold.critical_low >= threshold.low:
        return jsonify({"error": "critical_low must be < low"}), HTTPStatus.BAD_REQUEST
    if threshold.low >= threshold.high:
        return jsonify({"error": "low must be < high"}), HTTPStatus.BAD_REQUEST
    if threshold.high >= threshold.critical_high:
        return jsonify({"error": "high must be < critical_high"}), HTTPStatus.BAD_REQUEST

    with transactional_session():
        pass  # commit handled by context manager
    return jsonify(threshold.to_dict())


@settings_bp.route("/password", methods=["POST"])
def change_password() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    data = request.get_json(silent=True) or {}
    current_password = data.get("current_password", "")
    new_password = data.get("new_password", "")

    if not current_password or not new_password:
        return (
            jsonify({"error": "current_password and new_password required"}),
            HTTPStatus.BAD_REQUEST,
        )

    if not user.check_password(current_password):
        return jsonify({"error": "current password incorrect"}), HTTPStatus.UNAUTHORIZED

    if len(new_password) < 6:
        return (
            jsonify({"error": "new password must be at least 6 characters"}),
            HTTPStatus.BAD_REQUEST,
        )

    user.set_password(new_password)
    with transactional_session():
        pass  # commit handled by context manager
    return jsonify({"message": "password changed"})


@settings_bp.route("/email", methods=["POST"])
def update_email() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    data = request.get_json(silent=True) or {}
    new_email = data.get("email", "").strip()

    if not new_email:
        return jsonify({"error": "email required"}), HTTPStatus.BAD_REQUEST

    if "@" not in new_email or "." not in new_email:
        return jsonify({"error": "invalid email format"}), HTTPStatus.BAD_REQUEST

    existing = User.query.filter(User.email == new_email, User.id != user.id).first()
    if existing:
        return jsonify({"error": "email already in use"}), HTTPStatus.CONFLICT

    user.email = new_email
    with transactional_session():
        pass  # commit handled by context manager
    return jsonify({"email": user.email})


@settings_bp.route("/twilio/numbers", methods=["GET"])
def get_twilio_numbers() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    available = Config.get_twilio_numbers()
    return jsonify({
        "numbers": available,
        "current": user.twilio_from_number or Config.TWILIO_FROM_NUMBER or "",
    })


@settings_bp.route("/twilio", methods=["POST"])
def update_twilio() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    data = request.get_json(silent=True) or {}
    from_number = data.get("from_number", "").strip()
    new_phone = data.get("phone_number", "").strip() if "phone_number" in data else None

    if not from_number:
        return jsonify({"error": "from_number required"}), HTTPStatus.BAD_REQUEST

    available = Config.get_twilio_numbers()
    if from_number not in available:
        return jsonify({"error": "number not in configured Twilio numbers"}), HTTPStatus.BAD_REQUEST

    effective_phone = new_phone if new_phone is not None else (user.phone_number or "")
    if from_number == effective_phone:
        return (
            jsonify({"error": "from_number and phone_number must differ"}),
            HTTPStatus.BAD_REQUEST,
        )

    if new_phone is not None:
        user.phone_number = new_phone
    user.twilio_from_number = from_number
    with transactional_session():
        pass  # commit handled by context manager
    return jsonify({
        "from_number": user.twilio_from_number,
        "phone_number": user.phone_number,
    })


@settings_bp.route("/twilio/test", methods=["POST"])
def test_twilio_call() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    if not user.phone_number:
        return jsonify({"error": "no phone_number configured"}), HTTPStatus.BAD_REQUEST

    from bgmon_api.services.twilio_caller import _get_client

    client = _get_client()
    if client is None:
        return jsonify({"error": "Twilio not configured on server"}), HTTPStatus.SERVICE_UNAVAILABLE

    from_number = user.twilio_from_number or Config.TWILIO_FROM_NUMBER
    if not from_number:
        return jsonify({"error": "no from_number configured"}), HTTPStatus.BAD_REQUEST

    if from_number == user.phone_number:
        return (
            jsonify({"error": "from_number and phone_number must differ"}),
            HTTPStatus.BAD_REQUEST,
        )

    try:
        call = client.calls.create(
            to=user.phone_number,
            from_=from_number,
            twiml=(
                '<Response><Say voice="alice" language="de-DE">'
                "Dies ist ein Testanruf von bgmon. Die Twilio Anbindung funktioniert."
                "</Say></Response>"
            ),
        )

        from bgmon_api.models import LogEntry, LogEntryType
        note = (
            f"Testanruf an {user.display_name} ({user.email}) via Twilio: "
            f"from={from_number} to={user.phone_number}, status={call.status}"
        )
        db.session.add(LogEntry(
            user_id=user.id,
            entry_type=LogEntryType.ALARM,
            value=0,
            unit="",
            notes=note,
        ))
        with transactional_session():
            pass  # commit handled by context manager

        return jsonify({
            "message": "Test call initiated",
            "sid": call.sid,
            "to": user.phone_number,
            "from": from_number,
        })
    except Exception as exc:
        from bgmon_api.models import LogEntry, LogEntryType
        note = f"Testanruf an {user.display_name} ({user.email}) via Twilio FEHLGESCHLAGEN: {exc}"
        db.session.add(LogEntry(
            user_id=user.id,
            entry_type=LogEntryType.ALARM,
            value=0,
            unit="",
            notes=note,
        ))
        with transactional_session():
            pass  # commit handled by context manager
        logger.warning("Twilio test call for user %d failed: %s", user.id, exc)
        return (
            jsonify({"error": "Testanruf fehlgeschlagen"}),
            HTTPStatus.SERVICE_UNAVAILABLE,
        )


# ── ML endpoints ─────────────────────────────────────────────────────────


def _run_train(job_id: str) -> None:
    import time  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    from bgmon_api.app import _app  # noqa: PLC0415
    from bgmon_api.commands.train_predictor import _collect_training_data  # noqa: PLC0415
    from bgmon_api.services.model_publisher import publish_model  # noqa: PLC0415
    from bgmon_api.services.model_trainer import (  # noqa: PLC0415
        ModelTrainer,
        TrainingInsufficientError,
    )

    if _app is None:
        _put_job(job_id, {"kind": "train", "status": "failed", "error": "App not initialized"})
        return

    started = datetime.now(UTC)
    horizon_started: float | None = None
    horizon_costs: list[float] = []

    def report(stage: str, done: int, total: int, eta_s: float | None) -> None:
        _patch_job(
            job_id,
            stage=stage,
            done=done,
            total=total,
            elapsed_s=int((datetime.now(UTC) - started).total_seconds()),
            eta_s=None if eta_s is None else max(0, int(eta_s)),
        )

    def on_horizon(done: int, total: int) -> None:
        nonlocal horizon_started
        now = time.monotonic()
        if horizon_started is not None:
            horizon_costs.append(now - horizon_started)
        horizon_started = now
        remaining = total - done
        eta = _ML_TRAIN_TAIL_S
        if horizon_costs and remaining > 0:
            eta += sum(horizon_costs) / len(horizon_costs) * remaining
        report("train", done, total, eta)

    try:
        with _app.app_context():
            report("data", 0, len(Config.ML_HORIZONS), None)
            target_dir = Path(Config.model_dir())
            training_input = _collect_training_data()
            total_horizons = len(Config.ML_HORIZONS)

            trainer = ModelTrainer(cv_splits=min(5, max(2, training_input.sample_count - 1)))
            # Start the horizon clock only here so that reading the data does
            # not inflate the first measured horizon and skew the ETA.
            horizon_started = time.monotonic()
            result = trainer.train(training_input, progress=on_horizon)

            report("publish", total_horizons, total_horizons, _ML_TRAIN_TAIL_S)
            publish_model(result, target_dir)

            from bgmon_api.commands.train_predictor import (
                _create_training_log_entry,  # noqa: PLC0415
            )
            report("log", total_horizons, total_horizons, _ML_TRAIN_TAIL_S)
            _create_training_log_entry(result, training_input.sample_count)

            db.session.remove()

            _put_job(job_id, {
                    "kind": "train",
                    "status": "completed",
                    "started_at": started.isoformat(),
                    "stage": "done",
                    "done": total_horizons,
                    "total": total_horizons,
                    "duration_s": int((datetime.now(UTC) - started).total_seconds()),
                    "samples": training_input.sample_count,
                    "metrics": [
                        {"horizon": m.horizon_minutes, "baseline_mae": round(m.baseline_mae, 1),
                         "model_mae": round(m.model_mae, 1), "n_splits": m.n_splits}
                        for m in result.metrics
                    ],
                })
    except TrainingInsufficientError:
        _put_job(job_id, {
            "kind": "train",
            "status": "failed",
            "started_at": started.isoformat(),
            "error": "Nicht genügend Trainingsdaten (mind. 3 Samples nötig).",
        })
    except Exception:
        logger.exception("ML training job %s failed", job_id)
        _put_job(job_id, {
            "kind": "train",
            "status": "failed",
            "started_at": started.isoformat(),
            "error": "Training fehlgeschlagen.",
        })


@settings_bp.route("/ml/train", methods=["POST"])
def ml_train_start() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]
    if user.role != UserRole.ADMIN:
        return jsonify({"error": "forbidden"}), HTTPStatus.FORBIDDEN

    _fail_stale_jobs()
    if _has_running_job():
        return (
            jsonify({"error": "training already in progress"}),
            HTTPStatus.CONFLICT,
        )

    import uuid  # noqa: PLC0415

    job_id = uuid.uuid4().hex[:12]
    horizons = len(Config.ML_HORIZONS)
    previous_duration = _last_completed_duration("train")
    _put_job(job_id, {
        "kind": "train",
        "status": "running",
        "started_at": datetime.now(UTC).isoformat(),
        "stage": "starting",
        "done": 0,
        "total": horizons,
        "eta_s": previous_duration,
    })

    thread = threading.Thread(target=_run_train, args=(job_id,))
    thread.start()

    return jsonify({
        "job_id": job_id,
        "status": "running",
        "total": horizons,
        "last_duration_s": previous_duration,
    })


@settings_bp.route("/ml/train/<job_id>", methods=["GET"])
def ml_train_status(job_id: str) -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    job = _resolve_job(job_id)
    if not job:
        return jsonify({"error": "not_found"}), HTTPStatus.NOT_FOUND
    return jsonify(_job_response(job))


def _run_evaluate(job_id: str) -> None:
    """Execute flask predictor evaluate in a background thread."""
    import time  # noqa: PLC0415

    from bgmon_api.app import _app  # noqa: PLC0415
    from bgmon_api.services.prediction_evaluator import (  # noqa: PLC0415
        evaluate_saved_predictions,
    )

    if _app is None:
        _put_job(job_id, {"kind": "evaluate", "status": "failed", "error": "App not initialized"})
        return

    started = datetime.now(UTC)
    run_started: float | None = None
    run_costs: list[float] = []
    total_runs = 0

    def report(stage: str, done: int, total: int, eta_s: float | None) -> None:
        _patch_job(
            job_id,
            stage=stage,
            done=done,
            total=total,
            elapsed_s=int((datetime.now(UTC) - started).total_seconds()),
            eta_s=None if eta_s is None else max(0, int(eta_s)),
        )

    def on_run(done: int, total: int) -> None:
        """Called with (0, total) once loading finished, then per scored run."""
        nonlocal run_started, total_runs
        total_runs = total
        now = time.monotonic()
        if done == 0:
            # Loading finished and the run count is known; start the run clock.
            run_started = now
            report("score", 0, total, None)
            return
        if run_started is not None:
            run_costs.append(now - run_started)
        run_started = now
        remaining = total - done
        eta = _ML_EVAL_TAIL_S
        if run_costs and remaining > 0:
            eta += sum(run_costs) / len(run_costs) * remaining
        report("score", done, total, eta)

    try:
        with _app.app_context():
            report("load", 0, 0, None)
            evaluation = evaluate_saved_predictions(progress=on_run, keep_run_summaries=False)
            db.session.remove()
            summaries = [
                {
                    "horizon": s.horizon_minutes,
                    "model_version": s.model_version,
                    "mae": round(s.mae, 1) if s.mae is not None else None,
                    "matched_points": s.matched_points,
                    "completed_runs": s.completed_runs,
                    "run_count": s.run_count,
                }
                for s in evaluation.aggregate_summaries
            ]
            _put_job(job_id, {
                "kind": "evaluate",
                "status": "completed",
                "started_at": started.isoformat(),
                "stage": "done",
                "done": total_runs,
                "total": total_runs,
                "duration_s": int((datetime.now(UTC) - started).total_seconds()),
                "summaries": summaries,
                "quality": [s.to_dict() for s in evaluation.quality_summaries],
                "versions": [s.to_dict() for s in evaluation.version_comparisons],
                "window_days": Config.ML_EVAL_WINDOW_DAYS,
                "window_start": _iso(evaluation.window_start),
                "window_end": _iso(evaluation.window_end),
                "paired_window_start": _iso(evaluation.paired_window_start),
                "paired_window_end": _iso(evaluation.paired_window_end),
                "evaluated_runs": evaluation.evaluated_runs,
            })
    except Exception:
        logger.exception("ML evaluation job %s failed", job_id)
        _put_job(job_id, {
            "kind": "evaluate",
            "status": "failed",
            "started_at": started.isoformat(),
            "error": "Evaluierung fehlgeschlagen.",
        })


@settings_bp.route("/ml/evaluate", methods=["POST"])
def ml_evaluate_start() -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]
    if user.role != UserRole.ADMIN:
        return jsonify({"error": "forbidden"}), HTTPStatus.FORBIDDEN

    _fail_stale_jobs()
    if _has_running_job():
        return (
            jsonify({"error": "evaluation already in progress"}),
            HTTPStatus.CONFLICT,
        )

    import uuid  # noqa: PLC0415

    job_id = uuid.uuid4().hex[:12]
    previous_duration = _last_completed_duration("evaluate")
    _put_job(job_id, {
        "kind": "evaluate",
        "status": "running",
        "started_at": datetime.now(UTC).isoformat(),
        "stage": "starting",
        # The run count is only known once the evaluator has loaded the runs.
        "done": 0,
        "total": 0,
        "eta_s": previous_duration,
    })

    thread = threading.Thread(target=_run_evaluate, args=(job_id,))
    thread.start()

    return jsonify({
        "job_id": job_id,
        "status": "running",
        "last_duration_s": previous_duration,
    })


@settings_bp.route("/ml/evaluate/<job_id>", methods=["GET"])
def ml_evaluate_status(job_id: str) -> FlaskResponse | tuple[FlaskResponse, HTTPStatus]:
    user = get_current_user()
    if isinstance(user, tuple):
        return jsonify(user[0]), user[1]

    job = _resolve_job(job_id)
    if not job:
        return jsonify({"error": "not_found"}), HTTPStatus.NOT_FOUND
    return jsonify(_job_response(job))

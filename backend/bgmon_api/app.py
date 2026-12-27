"""Flask application factory for bgmon."""

import logging
import signal
import sys
import time as _time
from http import HTTPStatus
from pathlib import Path
from typing import cast

from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, Response, jsonify, request, send_from_directory
from flask_cors import CORS
from flask_limiter import RateLimitExceeded
from werkzeug.exceptions import NotFound

from bgmon_api.config import Config
from bgmon_api.extensions import db, limiter, migrate

logger = logging.getLogger(__name__)
_REQUEST_START_TIME_KEY = "bgmon.request_start_time"

leader = None
scheduler = None
_app: Flask | None = None


def _libre_job() -> None:
    """Fetch Libre data (runs in scheduler)."""
    from bgmon_api.thread_tracer import snapshot
    snapshot("libre_fetch", "before")
    global leader
    if leader is not None and leader.is_leader and _app is not None:
        with _app.app_context():
            try:
                from bgmon_api.services.libre_fetcher import fetch_and_store
                fetch_and_store()
            finally:
                db.session.remove()
    snapshot("libre_fetch", "after")


def _leader_heartbeat() -> None:
    """Renew leader lease (runs in scheduler)."""
    from bgmon_api.thread_tracer import snapshot
    snapshot("leader_heartbeat", "before")
    global leader
    if leader is not None and _app is not None:
        with _app.app_context():
            try:
                leader.daemon_renew_loop()
            finally:
                db.session.remove()
    snapshot("leader_heartbeat", "after")


def _alarm_job() -> None:
    """Evaluate alarms (runs in scheduler)."""
    from bgmon_api.thread_tracer import snapshot
    snapshot("alarm_eval", "before")
    global leader
    if leader is not None and leader.is_leader and _app is not None:
        with _app.app_context():
            try:
                from bgmon_api.services.alarm_evaluator import evaluate_alarms
                evaluate_alarms()
            finally:
                db.session.remove()
    snapshot("alarm_eval", "after")


def _profile_schedule_job() -> None:
    """Check profile schedules (runs in scheduler)."""
    from bgmon_api.thread_tracer import snapshot
    snapshot("profile_schedule", "before")
    global leader
    if leader is not None and leader.is_leader and _app is not None:
        with _app.app_context():
            try:
                from bgmon_api.services.alarm_evaluator import check_profile_schedules
                check_profile_schedules()
            finally:
                db.session.remove()
    snapshot("profile_schedule", "after")


def _streak_job() -> None:
    """Check and log streak (runs in scheduler)."""
    from bgmon_api.thread_tracer import snapshot
    snapshot("streak_check", "before")
    global leader
    if leader is not None and leader.is_leader and _app is not None:
        with _app.app_context():
            try:
                from bgmon_api.routes.dashboard import check_and_log_badges, check_and_log_streak
                check_and_log_streak()
                check_and_log_badges()
            finally:
                db.session.remove()
    snapshot("streak_check", "after")


def _prediction_job() -> None:
    """Generate ML predictions (runs in scheduler)."""
    from bgmon_api.thread_tracer import snapshot
    snapshot("prediction", "before")
    global leader
    if leader is not None and leader.is_leader and _app is not None:
        with _app.app_context():
            try:
                from bgmon_api.models import User, UserRole
                from bgmon_api.services.predictor import predict_current
                patient = User.query.filter_by(role=UserRole.PATIENT).first()
                if patient is not None:
                    predict_current(user_id=patient.id)
            finally:
                db.session.remove()
    snapshot("prediction", "after")


def _prediction_retention_job() -> None:
    """Delete prediction runs past the retention window (runs in scheduler)."""
    from bgmon_api.thread_tracer import snapshot
    snapshot("prediction_retention", "before")
    global leader
    if leader is not None and leader.is_leader and _app is not None:
        with _app.app_context():
            try:
                from bgmon_api.services.retention import delete_old_prediction_runs
                delete_old_prediction_runs(Config.PREDICTION_RETENTION_DAYS)
            except Exception:
                logger.exception("prediction retention failed")
            finally:
                db.session.remove()
    snapshot("prediction_retention", "after")


def create_app(config_class: type[Config] = Config) -> Flask:
    """Create and configure the Flask application."""
    global leader, scheduler, _app
    if _app is not None:
        return _app

    app = Flask(__name__, static_folder="static/dist", static_url_path="/static")
    app.config.from_object(config_class)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    db.init_app(app)
    migrate.init_app(app, db)

    CORS(app, resources={r"/api/*": {"origins": "*"}})
    limiter.init_app(app)

    import bgmon_api.models  # noqa: F401
    from bgmon_api.routes.alarms import alarms_bp
    from bgmon_api.routes.auth import auth_bp
    from bgmon_api.routes.dashboard import dashboard_bp
    from bgmon_api.routes.family import family_bp
    from bgmon_api.routes.ke_estimator import ke_estimator_bp
    from bgmon_api.routes.log import log_bp
    from bgmon_api.routes.night import night_bp
    from bgmon_api.routes.notifications import notifications_bp
    from bgmon_api.routes.report import report_bp
    from bgmon_api.routes.settings import settings_bp
    from bgmon_api.routes.shifts import shifts_bp
    from bgmon_api.routes.users import users_bp

    app.register_blueprint(alarms_bp, url_prefix="/api/alarms")
    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(dashboard_bp, url_prefix="/api/dashboard")
    app.register_blueprint(family_bp, url_prefix="/api/family")
    app.register_blueprint(ke_estimator_bp, url_prefix="/api/ai")
    app.register_blueprint(log_bp, url_prefix="/api/log")
    app.register_blueprint(night_bp, url_prefix="/api/night")
    app.register_blueprint(notifications_bp)
    app.register_blueprint(report_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(shifts_bp, url_prefix="/api/shifts")
    app.register_blueprint(users_bp, url_prefix="/api/users")

    from bgmon_api.commands.train_predictor import register_commands
    from bgmon_api.seed import bootstrap_admin

    register_commands(app)

    with app.app_context():
        bootstrap_admin()

    from bgmon_api.routes.dashboard import check_and_log_streak
    from bgmon_api.services.leader import RowLeaseLeader

    leader = RowLeaseLeader()

    from apscheduler.executors.pool import ThreadPoolExecutor
    executors = {
        'default': ThreadPoolExecutor(max_workers=2)
    }
    job_defaults = {
        'coalesce': True,
        'max_instances': 1,
        'misfire_grace_time': 120,
        'executor': 'default'
    }
    scheduler = BackgroundScheduler(
        daemon=True,
        executors=executors,
        job_defaults=job_defaults
    )

    scheduler.add_job(
        _leader_heartbeat,
        "interval",
        seconds=Config.LEADER_RENEW_S,
        id="leader_heartbeat",
        max_instances=1,
    )
    scheduler.add_job(
        _libre_job,
        "interval",
        seconds=60,
        id="libre_fetch",
        max_instances=1,
    )
    scheduler.add_job(
        _alarm_job,
        "interval",
        seconds=30,
        id="alarm_eval",
        max_instances=1,
    )
    scheduler.add_job(
        _profile_schedule_job,
        "interval",
        seconds=60,
        id="profile_schedule",
        max_instances=1,
    )
    scheduler.add_job(
        _streak_job,
        "interval",
        seconds=900,
        id="streak_check",
        max_instances=1,
    )
    scheduler.add_job(
        _prediction_job,
        "interval",
        minutes=5,
        id="prediction",
        max_instances=1,
    )
    scheduler.add_job(
        _prediction_retention_job,
        "cron",
        hour=4,
        minute=15,
        id="prediction_retention",
        max_instances=1,
    )

    if Config.SCHEDULER_ENABLED:
        import os
        if os.environ.get('BGMON_STANDALONE_SCHEDULER') == '1':
            scheduler.start()
            with app.app_context():
                try:
                    check_and_log_streak()
                except Exception:
                    logger.exception("Initial streak recalc failed")
        else:
            logger.info("Scheduler disabled for Gunicorn workers (run run_scheduler.py separately)")

    @app.before_request
    def _start_timer() -> None:
        request.environ[_REQUEST_START_TIME_KEY] = _time.time()

    @app.after_request
    def _log_request_time(response: Response) -> Response:
        start = request.environ.get(_REQUEST_START_TIME_KEY)
        if isinstance(start, (int, float)):
            elapsed = (_time.time() - start) * 1000
            if elapsed > 500:
                logger.warning(
                    "SLOW REQUEST %s %s — %.0fms",
                    request.method, request.path, elapsed,
                )
            else:
                logger.info(
                    "%s %s — %.0fms",
                    request.method, request.path, elapsed,
                )
        return response

    @app.errorhandler(RateLimitExceeded)
    def _rate_limit_exceeded(_error: RateLimitExceeded) -> tuple[Response, HTTPStatus]:
        """Return API-safe JSON instead of Flask-Limiter's default HTML page."""
        return jsonify({"error": "rate_limit_exceeded"}), HTTPStatus.TOO_MANY_REQUESTS

    @app.get("/health")
    def health() -> Response:
        from datetime import UTC, datetime

        from bgmon_api.models import GlucoseReading

        libre_ok = False
        last_reading = None
        try:
            last_reading = (
                GlucoseReading.query
                .order_by(GlucoseReading.timestamp.desc())
                .first()
            )
            if last_reading:
                age_seconds = (
                    (datetime.now(UTC) - last_reading.timestamp.replace(tzinfo=UTC))
                    .total_seconds()
                )
                age_minutes = age_seconds / 60
                libre_ok = age_minutes < 10
        except Exception:
            pass

        return cast(
            Response,
            jsonify(
                {
                    "status": "ok",
                    "is_leader": leader.is_leader if leader else False,
                    "instance_id": leader.instance_id[:8] if leader else None,
                    "last_libre_fetch_at": (
                        last_reading.timestamp.isoformat() if last_reading else None
                    ),
                    "last_libre_fetch_status": "ok" if libre_ok else "no_data",
                }
            ),
        )

    @app.get("/")
    def index() -> Response:
        return send_from_directory(app.static_folder or "static/dist", "index.html")

    @app.get("/<path:filename>")
    def static_files(filename: str) -> Response:
        """Serve built assets, then let extensionless paths enter the SPA."""
        static_folder = app.static_folder or "static/dist"
        try:
            return send_from_directory(static_folder, filename)
        except NotFound:
            if filename == "api" or filename.startswith("api/") or "." in Path(filename).name:
                raise
            return send_from_directory(static_folder, "index.html")

    @app.get("/api/version")
    def version_info() -> Response:
        import os
        sha = os.environ.get("BGMON_VERSION", "unknown")
        return cast(Response, jsonify({"version": sha}))

    _app = app
    return app


def _shutdown(signum: int, _frame: object) -> None:
    logging.info("Received signal %s, shutting down...", signum)
    if scheduler is not None:
        scheduler.shutdown(wait=False)
    sys.exit(0)


signal.signal(signal.SIGTERM, _shutdown)
signal.signal(signal.SIGINT, _shutdown)

app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)

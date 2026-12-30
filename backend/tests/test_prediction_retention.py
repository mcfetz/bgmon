"""Retention cleanup for prediction runs/points."""

from datetime import UTC, datetime, timedelta

from bgmon_api.models import PredictionPoint, PredictionRun
from bgmon_api.services.retention import delete_old_prediction_runs


def _run(db, user_id: int, days_ago: int, points: int = 2) -> PredictionRun:
    generated = datetime.now(UTC) - timedelta(days=days_ago)
    run = PredictionRun(
        user_id=user_id,
        generated_at=generated,
        context_end_at=generated,
        horizon_minutes=30,
        model_version="test-model",
    )
    db.add(run)
    db.flush()
    for i in range(points):
        db.add(
            PredictionPoint(
                run_id=run.id,
                timestamp=generated + timedelta(minutes=2 * (i + 1)),
                predicted_sgv=120.0 + i,
            )
        )
    db.commit()
    return run


def test_deletes_old_runs_and_their_points(db_session, patient_user):
    old = _run(db_session, patient_user.id, days_ago=120, points=3)
    fresh = _run(db_session, patient_user.id, days_ago=10, points=2)
    old_id, fresh_id = old.id, fresh.id

    deleted = delete_old_prediction_runs(90)

    assert deleted == 1
    db_session.expire_all()
    assert db_session.query(PredictionRun).filter_by(id=old_id).count() == 0
    assert db_session.query(PredictionRun).filter_by(id=fresh_id).count() == 1
    # Cascade removed the old points, kept the fresh ones.
    assert db_session.query(PredictionPoint).filter_by(run_id=old_id).count() == 0
    assert db_session.query(PredictionPoint).filter_by(run_id=fresh_id).count() == 2


def test_keeps_everything_within_retention(db_session, patient_user):
    _run(db_session, patient_user.id, days_ago=10)
    _run(db_session, patient_user.id, days_ago=89)

    assert delete_old_prediction_runs(90) == 0
    assert db_session.query(PredictionRun).count() == 2


def test_zero_or_negative_days_disables_cleanup(db_session, patient_user):
    _run(db_session, patient_user.id, days_ago=400)

    assert delete_old_prediction_runs(0) == 0
    assert delete_old_prediction_runs(-5) == 0
    assert db_session.query(PredictionRun).count() == 1


def test_batches_cover_all_old_runs(db_session, patient_user):
    for _ in range(5):
        _run(db_session, patient_user.id, days_ago=200, points=1)

    deleted = delete_old_prediction_runs(90, batch_size=2)

    assert deleted == 5
    assert db_session.query(PredictionRun).count() == 0
    assert db_session.query(PredictionPoint).count() == 0


def test_cutoff_uses_generated_at(db_session, patient_user):
    # Generated 100 days ago but points far in the future: gone — retention
    # keys on the run's generated_at, not on the point timestamps.
    run = _run(db_session, patient_user.id, days_ago=1, points=1)
    run.generated_at = datetime.now(UTC) - timedelta(days=100)
    db_session.commit()

    assert delete_old_prediction_runs(90) == 1

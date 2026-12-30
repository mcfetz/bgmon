"""Retention cleanup for stored prediction data.

``prediction_points`` grows with every forecast generation (each new CGM
reading produces a run per horizon). Nothing in the app ever deleted old
runs, so the table reached 4.2 M rows / 646 MB in five months. This module
trims runs older than a retention window; their points go with them through
the ON DELETE CASCADE foreign key.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from bgmon_api.extensions import db
from bgmon_api.models import PredictionRun

logger = logging.getLogger(__name__)

# Delete in slices so a big backlog (first run after enabling retention)
# does not hold one long lock on prediction_runs / prediction_points.
_BATCH_SIZE = 5000


def delete_old_prediction_runs(
    days: int,
    *,
    now: datetime | None = None,
    batch_size: int = _BATCH_SIZE,
) -> int:
    """Delete prediction runs older than ``days`` and return how many went.

    ``days <= 0`` disables the cleanup (returns 0). Points are removed by the
    database via ``prediction_points_run_id_fkey ON DELETE CASCADE``; the ORM
    bulk delete therefore does not need to load them.
    """
    if days <= 0:
        return 0

    cutoff = (now or datetime.now(UTC)) - timedelta(days=days)
    total = 0
    while True:
        ids = db.session.scalars(
            select(PredictionRun.id)
            .where(PredictionRun.generated_at < cutoff)
            .order_by(PredictionRun.id)
            .limit(batch_size)
        ).all()
        if not ids:
            break

        deleted = (
            db.session.query(PredictionRun)
            .filter(PredictionRun.id.in_(ids))
            .delete(synchronize_session=False)
        )
        db.session.commit()
        total += deleted
        if deleted < batch_size:
            break

    if total:
        logger.info(
            "prediction retention: deleted %d runs generated before %s (retention %d days)",
            total,
            cutoff.isoformat(),
            days,
        )
    return total

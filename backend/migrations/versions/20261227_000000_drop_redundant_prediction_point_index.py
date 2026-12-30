"""drop redundant single-column index on prediction_points.run_id

The unique constraint ``uq_prediction_point_run_ts`` on
(run_id, timestamp) already covers lookups by run_id (leading column),
so ``ix_prediction_points_run_id`` is pure write/storage overhead
(measured 35 MB on the production database).

Revision ID: 20261227_000000
Revises: 20261120_000000
Create Date: 2026-12-27 00:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = '20261227_000000'
down_revision = '20261120_000000'
branch_labels = None
depends_on = None

_TABLE = 'prediction_points'
_INDEX = 'ix_prediction_points_run_id'


def upgrade():
    insp = sa.inspect(op.get_bind())
    names = {ix['name'] for ix in insp.get_indexes(_TABLE)}
    if _INDEX in names:
        op.drop_index(_INDEX, table_name=_TABLE)


def downgrade():
    insp = sa.inspect(op.get_bind())
    names = {ix['name'] for ix in insp.get_indexes(_TABLE)}
    if _INDEX not in names:
        op.create_index(_INDEX, _TABLE, ['run_id'])

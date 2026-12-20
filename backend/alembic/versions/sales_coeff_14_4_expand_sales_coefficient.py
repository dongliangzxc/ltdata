"""Expand sales coefficient precision for storage-safe dynamic validation.

Revision ID: sales_coeff_14_4
Revises: p93a1b2c3d4e5
Create Date: 2026-12-17
"""
from alembic import op
import sqlalchemy as sa


revision = "sales_coeff_14_4"
down_revision = "p93a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("match_results") as batch_op:
        batch_op.alter_column(
            "sales_coefficient",
            existing_type=sa.Numeric(7, 4),
            type_=sa.Numeric(14, 4),
            existing_nullable=True,
        )


def downgrade() -> None:
    if not op.get_context().as_sql and op.get_bind().execute(sa.text(
        "SELECT 1 FROM match_results WHERE ABS(sales_coefficient) > 999.9999 LIMIT 1"
    )).first():
        raise RuntimeError("已存在超出旧精度的销量系数，不能缩小字段")
    with op.batch_alter_table("match_results") as batch_op:
        batch_op.alter_column(
            "sales_coefficient",
            existing_type=sa.Numeric(14, 4),
            type_=sa.Numeric(7, 4),
            existing_nullable=True,
        )

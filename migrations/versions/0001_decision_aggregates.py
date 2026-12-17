"""Create the decision request aggregate snapshot table.

Revision ID: 0001_decision_aggregates
Revises: None
"""

from alembic import op
import sqlalchemy as sa

revision = "0001_decision_aggregates"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "decision_request_aggregates",
        sa.Column("request_id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "schema_version > 0",
            name="ck_decision_request_aggregates_schema_version_positive",
        ),
    )


def downgrade() -> None:
    op.drop_table("decision_request_aggregates")
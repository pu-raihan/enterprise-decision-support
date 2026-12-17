"""Relational storage for versioned decision request aggregate snapshots."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import CheckConstraint, Integer, Text, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class DecisionRequestAggregate(Base):
    __tablename__ = "decision_request_aggregates"
    __table_args__ = (
        CheckConstraint(
            "schema_version > 0",
            name="ck_decision_request_aggregates_schema_version_positive",
        ),
    )

    request_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
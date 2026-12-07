from __future__ import annotations

from pydantic import Field, field_validator

from backend.domain.common import FrozenBaseModel, UUIDValue


class IntegrationValidationIssue(FrozenBaseModel):
    relationship: str = Field(min_length=1)
    source_entity_type: str | None = None
    source_entity_id: UUIDValue | None = None
    target_entity_type: str | None = None
    target_entity_id: UUIDValue | None = None
    explanation: str = Field(min_length=1)

    @field_validator("relationship", "explanation")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("required text must contain non-whitespace characters")
        return value

    @field_validator("source_entity_type", "target_entity_type")
    @classmethod
    def validate_optional_entity_type(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("entity type must contain non-whitespace characters")
        return value


class IntegrationValidationReport(FrozenBaseModel):
    issues: tuple[IntegrationValidationIssue, ...] = ()

    @property
    def is_valid(self) -> bool:
        return not self.issues

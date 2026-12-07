from decimal import Decimal
from datetime import datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError
from pydantic_core import ValidationError as PydanticFrozenInstanceError

from backend.domain.mcda import (
    AlternativeScore,
    AlternativeScoreStatus,
    MCDAProposal,
    MCDACalculationMethod,
    MCDACriterion,
    MCDACriterionDirection,
    MCDACriterionStatus,
    MCDAProposalStatus,
    HumanMCDARevision,
    HumanMCDARevisionStatus,
    HumanRevisionAlternativeScore,
    HumanRevisionCriterion,
    ApprovedAlternativeScore,
    ApprovedMCDACriterion,
    ApprovedMCDA,
    ApprovedMCDAStatus,
    ApprovedNormalizationMethod,
)


def criterion_data(proposal_id: object | None = None, weight: str = "0.5") -> dict:
    return {
        "id": uuid4(),
        "proposal_id": proposal_id or uuid4(),
        "name": "Market Growth",
        "description": "Expected market growth",
        "direction": "Maximize",
        "weight": weight,
        "scale": "fixed-growth-percent",
        "fixed_minimum": "0",
        "fixed_maximum": "100",
        "status": "Proposed",
    }


def alternative_score_data(proposal_id: object, criterion_id: object) -> dict:
    return {
        "id": uuid4(),
        "proposal_id": proposal_id,
        "alternative_id": uuid4(),
        "criterion_id": criterion_id,
        "proposed_score": "75.125",
        "score_status": "Provided",
        "rationale": "Evidence-supported score",
        "evidence_ids": (uuid4(),),
        "created_at_utc": "2026-12-06T10:00:00Z",
    }


def proposal_data() -> dict:
    proposal_id = uuid4()
    criterion_one = criterion_data(proposal_id, "0.4")
    criterion_two = criterion_data(proposal_id, "0.6")
    criterion_two["name"] = "Entry Cost"
    criterion_two["direction"] = "Minimize"
    criterion_two["fixed_minimum"] = "0"
    criterion_two["fixed_maximum"] = "1000000"
    score_one = alternative_score_data(proposal_id, criterion_one["id"])
    score_two = alternative_score_data(proposal_id, criterion_two["id"])

    return {
        "id": proposal_id,
        "decision_request_id": uuid4(),
        "agent_execution_id": uuid4(),
        "workflow_execution_id": uuid4(),
        "status": "Proposed",
        "calculation_method": "WeightedSum",
        "normalization_method": "FixedScale0To1",
        "proposed_weight_sum": "1.0",
        "created_at_utc": "2026-12-06T10:00:00Z",
        "criteria": (criterion_one, criterion_two),
        "alternative_scores": (score_one, score_two),
    }


def test_valid_mcda_proposal() -> None:
    model = MCDAProposal.model_validate(proposal_data())
    assert model.status == MCDAProposalStatus.PROPOSED
    assert model.calculation_method == MCDACalculationMethod.WEIGHTED_SUM


@pytest.mark.parametrize(
    "field",
    ["id", "decision_request_id", "agent_execution_id", "workflow_execution_id", "status", "calculation_method", "normalization_method", "created_at_utc", "criteria"],
)
def test_proposal_rejects_missing_required_fields(field: str) -> None:
    data = proposal_data()
    data.pop(field)
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


@pytest.mark.parametrize("field", ["id", "decision_request_id", "agent_execution_id", "workflow_execution_id"])
def test_proposal_rejects_invalid_uuid(field: str) -> None:
    data = proposal_data()
    data[field] = "not-a-uuid"
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


@pytest.mark.parametrize("status", ["Withdrawn", "Superseded", "Rejected"])
def test_proposal_accepts_non_proposed_statuses(status: str) -> None:
    data = proposal_data()
    data["status"] = status
    assert MCDAProposal.model_validate(data).status.value == status


def test_proposal_rejects_invalid_status() -> None:
    data = proposal_data()
    data["status"] = "Approved"
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


def test_proposal_rejects_unsupported_calculation_method() -> None:
    data = proposal_data()
    data["calculation_method"] = "TOPSIS"
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


def test_proposal_rejects_empty_normalization_method() -> None:
    data = proposal_data()
    data["normalization_method"] = ""
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


def test_proposal_preserves_proposed_weight_sum_decimal() -> None:
    data = proposal_data()
    data["proposed_weight_sum"] = "1.000"
    model = MCDAProposal.model_validate(data)
    assert model.proposed_weight_sum == Decimal("1.000")


@pytest.mark.parametrize("value", [1.0, True])
def test_proposal_rejects_float_or_boolean_weight_sum(value: object) -> None:
    data = proposal_data()
    data["proposed_weight_sum"] = value
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


def test_proposal_rejects_naive_timestamp() -> None:
    data = proposal_data()
    data["created_at_utc"] = datetime(2026, 12, 6, 10, 0)
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


def test_proposal_rejects_non_utc_timestamp() -> None:
    data = proposal_data()
    data["created_at_utc"] = "2026-12-06T10:00:00+01:00"
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


def test_proposal_rejects_unexpected_field() -> None:
    data = proposal_data()
    data["approved_at_utc"] = "2026-12-06T10:00:00Z"
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


def test_valid_mcda_criterion() -> None:
    model = MCDACriterion.model_validate(criterion_data())
    assert model.weight == Decimal("0.5")


@pytest.mark.parametrize("field", ["id", "proposal_id", "name", "description", "direction", "weight", "scale", "fixed_minimum", "fixed_maximum", "status"])
def test_criterion_rejects_missing_required_fields(field: str) -> None:
    data = criterion_data()
    data.pop(field)
    with pytest.raises(ValidationError):
        MCDACriterion.model_validate(data)


@pytest.mark.parametrize("field", ["id", "proposal_id"])
def test_criterion_rejects_invalid_uuid(field: str) -> None:
    data = criterion_data()
    data[field] = "not-a-uuid"
    with pytest.raises(ValidationError):
        MCDACriterion.model_validate(data)


def test_criterion_rejects_invalid_direction() -> None:
    data = criterion_data()
    data["direction"] = "Neutral"
    with pytest.raises(ValidationError):
        MCDACriterion.model_validate(data)


@pytest.mark.parametrize("status", ["Superseded", "Rejected"])
def test_criterion_accepts_valid_statuses(status: str) -> None:
    data = criterion_data()
    data["status"] = status
    assert MCDACriterion.model_validate(data).status.value == status


def test_criterion_rejects_invalid_status() -> None:
    data = criterion_data()
    data["status"] = "Approved"
    with pytest.raises(ValidationError):
        MCDACriterion.model_validate(data)


def test_criterion_name_maximum_length() -> None:
    data = criterion_data()
    data["name"] = "A" * 200
    assert MCDACriterion.model_validate(data).name


def test_criterion_rejects_name_over_200_characters() -> None:
    data = criterion_data()
    data["name"] = "A" * 201
    with pytest.raises(ValidationError):
        MCDACriterion.model_validate(data)


def test_criterion_rejects_empty_description_and_scale() -> None:
    data = criterion_data()
    data["description"] = ""
    with pytest.raises(ValidationError):
        MCDACriterion.model_validate(data)

    data = criterion_data()
    data["scale"] = ""
    with pytest.raises(ValidationError):
        MCDACriterion.model_validate(data)


@pytest.mark.parametrize("minimum,maximum", [(100, 100), (100, 99), (100, -1)])
def test_criterion_rejects_invalid_fixed_scale(minimum: str, maximum: str) -> None:
    data = criterion_data()
    data["fixed_minimum"] = str(minimum)
    data["fixed_maximum"] = str(maximum)
    with pytest.raises(ValidationError):
        MCDACriterion.model_validate(data)


def test_criterion_preserves_decimal_precision() -> None:
    data = criterion_data()
    data["weight"] = "0.1250"
    data["fixed_minimum"] = "-12.500"
    data["fixed_maximum"] = "88.125"
    model = MCDACriterion.model_validate(data)
    assert model.weight == Decimal("0.1250")
    assert model.fixed_minimum == Decimal("-12.500")
    assert model.fixed_maximum == Decimal("88.125")


@pytest.mark.parametrize("field", ["weight", "fixed_minimum", "fixed_maximum"])
@pytest.mark.parametrize("value", [1.25, True])
def test_criterion_rejects_float_or_boolean_decimal(field: str, value: object) -> None:
    data = criterion_data()
    data[field] = value
    with pytest.raises(ValidationError):
        MCDACriterion.model_validate(data)


@pytest.mark.parametrize("field", ["name", "description", "scale"])
def test_criterion_rejects_whitespace_only_text(field: str) -> None:
    data = criterion_data()
    data[field] = "   \t\n"
    with pytest.raises(ValidationError):
        MCDACriterion.model_validate(data)


def test_proposal_rejects_whitespace_only_normalization_method() -> None:
    data = proposal_data()
    data["normalization_method"] = " \t\n"
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


def test_proposal_accepts_omitted_proposed_weight_sum() -> None:
    data = proposal_data()
    data["proposed_weight_sum"] = None
    model = MCDAProposal.model_validate(data)
    assert model.proposed_weight_sum is None


def test_proposal_accepts_matching_proposed_weight_sum() -> None:
    data = proposal_data()
    data["proposed_weight_sum"] = "1.000"
    model = MCDAProposal.model_validate(data)
    assert model.proposed_weight_sum == Decimal("1.000")


def test_proposal_rejects_mismatching_proposed_weight_sum() -> None:
    data = proposal_data()
    data["proposed_weight_sum"] = "0.9"
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


def test_valid_provided_alternative_score() -> None:
    proposal_id = uuid4()
    criterion_id = uuid4()
    model = AlternativeScore.model_validate(alternative_score_data(proposal_id, criterion_id))
    assert model.score_status == AlternativeScoreStatus.PROVIDED


def test_missing_alternative_score_without_score() -> None:
    data = alternative_score_data(uuid4(), uuid4())
    data["score_status"] = "Missing"
    data["proposed_score"] = None
    model = AlternativeScore.model_validate(data)
    assert model.proposed_score is None


def test_provided_score_requires_proposed_score() -> None:
    data = alternative_score_data(uuid4(), uuid4())
    data["proposed_score"] = None
    with pytest.raises(ValidationError):
        AlternativeScore.model_validate(data)


def test_missing_score_rejects_proposed_score() -> None:
    data = alternative_score_data(uuid4(), uuid4())
    data["score_status"] = "Missing"
    with pytest.raises(ValidationError):
        AlternativeScore.model_validate(data)


def test_alternative_score_rejects_invalid_status() -> None:
    data = alternative_score_data(uuid4(), uuid4())
    data["score_status"] = "Unknown"
    with pytest.raises(ValidationError):
        AlternativeScore.model_validate(data)


@pytest.mark.parametrize("field", ["id", "proposal_id", "alternative_id", "criterion_id"])
def test_alternative_score_rejects_invalid_uuid(field: str) -> None:
    data = alternative_score_data(uuid4(), uuid4())
    data[field] = "not-a-uuid"
    with pytest.raises(ValidationError):
        AlternativeScore.model_validate(data)


def test_alternative_score_rejects_invalid_evidence_uuid() -> None:
    data = alternative_score_data(uuid4(), uuid4())
    data["evidence_ids"] = ("not-a-uuid",)
    with pytest.raises(ValidationError):
        AlternativeScore.model_validate(data)


def test_alternative_score_preserves_decimal_precision() -> None:
    data = alternative_score_data(uuid4(), uuid4())
    data["proposed_score"] = "75.1250"
    model = AlternativeScore.model_validate(data)
    assert model.proposed_score == Decimal("75.1250")


@pytest.mark.parametrize("value", [75.125, True])
def test_alternative_score_rejects_float_or_boolean(value: object) -> None:
    data = alternative_score_data(uuid4(), uuid4())
    data["proposed_score"] = value
    with pytest.raises(ValidationError):
        AlternativeScore.model_validate(data)


def test_alternative_score_rejects_naive_timestamp() -> None:
    data = alternative_score_data(uuid4(), uuid4())
    data["created_at_utc"] = datetime(2026, 12, 6, 10, 0)
    with pytest.raises(ValidationError):
        AlternativeScore.model_validate(data)


def test_alternative_score_rejects_non_utc_timestamp() -> None:
    data = alternative_score_data(uuid4(), uuid4())
    data["created_at_utc"] = "2026-12-06T10:00:00+01:00"
    with pytest.raises(ValidationError):
        AlternativeScore.model_validate(data)


def test_alternative_score_rejects_unexpected_field() -> None:
    data = alternative_score_data(uuid4(), uuid4())
    data["approved_by"] = "reviewer-001"
    with pytest.raises(ValidationError):
        AlternativeScore.model_validate(data)


def test_complete_proposal_weights_sum_to_one() -> None:
    model = MCDAProposal.model_validate(proposal_data())
    assert sum((criterion.weight for criterion in model.criteria), Decimal("0")) == Decimal("1.0")


def test_complete_proposal_rejects_weights_not_summing_to_one() -> None:
    data = proposal_data()
    data["criteria"][1]["weight"] = "0.5"
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


def test_partial_criterion_is_not_treated_as_complete_proposal() -> None:
    data = criterion_data(weight="0.25")
    model = MCDACriterion.model_validate(data)
    assert model.weight == Decimal("0.25")


def test_nested_collections_are_immutable() -> None:
    model = MCDAProposal.model_validate(proposal_data())
    assert isinstance(model.criteria, tuple)
    assert isinstance(model.alternative_scores, tuple)


def test_nested_criterion_proposal_id_must_match() -> None:
    data = proposal_data()
    data["criteria"][0]["proposal_id"] = uuid4()
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


def test_nested_alternative_score_proposal_id_must_match() -> None:
    data = proposal_data()
    data["alternative_scores"][0]["proposal_id"] = uuid4()
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


def test_nested_score_must_reference_nested_criterion() -> None:
    data = proposal_data()
    data["alternative_scores"][0]["criterion_id"] = uuid4()
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


def test_duplicate_alternative_score_key_is_rejected() -> None:
    data = proposal_data()
    duplicate = dict(data["alternative_scores"][0])
    duplicate["id"] = uuid4()
    data["alternative_scores"] = (data["alternative_scores"][0], duplicate)
    with pytest.raises(ValidationError):
        MCDAProposal.model_validate(data)


def human_revision_criterion_data(revision_id: object, weight: str = "0.5") -> dict:
    return {
        "id": uuid4(),
        "revision_id": revision_id,
        "criterion_key": "market-growth",
        "name": "Market Growth",
        "description": "Revised expected market growth",
        "direction": "Maximize",
        "weight": weight,
        "fixed_minimum": "0",
        "fixed_maximum": "100",
        "scale_validity_status": "Valid",
    }


def human_revision_score_data(revision_id: object, criterion_key: str = "market-growth") -> dict:
    return {
        "id": uuid4(),
        "revision_id": revision_id,
        "alternative_id": uuid4(),
        "criterion_key": criterion_key,
        "revised_score": "75.125",
        "missing_score": False,
        "evidence_ids": (uuid4(),),
        "rationale": "Human-reviewed score",
    }


def human_revision_data() -> dict:
    revision_id = uuid4()
    criterion_one = human_revision_criterion_data(revision_id, "0.4")
    criterion_two = human_revision_criterion_data(revision_id, "0.6")
    criterion_two["criterion_key"] = "entry-cost"
    criterion_two["name"] = "Entry Cost"
    criterion_two["direction"] = "Minimize"
    criterion_two["fixed_maximum"] = "1000000"

    score_one = human_revision_score_data(revision_id, "market-growth")
    score_two = human_revision_score_data(revision_id, "entry-cost")

    return {
        "id": revision_id,
        "source_proposal_id": uuid4(),
        "approval_record_id": uuid4(),
        "calculation_method": "WeightedSum",
        "normalization_method": "RevisionFixedScale0To1",
        "reviewer_id": "reviewer-001",
        "reviewer_role": "DecisionReviewer",
        "created_at_utc": "2026-12-06T10:00:00Z",
        "status": "Active",
        "criteria": (criterion_one, criterion_two),
        "alternative_scores": (score_one, score_two),
    }


def test_valid_human_revision() -> None:
    model = HumanMCDARevision.model_validate(human_revision_data())
    assert model.status == HumanMCDARevisionStatus.ACTIVE


@pytest.mark.parametrize(
    "field",
    [
        "id",
        "source_proposal_id",
        "approval_record_id",
        "calculation_method",
        "normalization_method",
        "reviewer_id",
        "reviewer_role",
        "created_at_utc",
        "status",
        "criteria",
    ],
)
def test_revision_rejects_missing_required_fields(field: str) -> None:
    data = human_revision_data()
    data.pop(field)
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


@pytest.mark.parametrize("field", ["id", "source_proposal_id", "approval_record_id"])
def test_revision_rejects_invalid_uuid(field: str) -> None:
    data = human_revision_data()
    data[field] = "not-a-uuid"
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


def test_revision_rejects_invalid_status() -> None:
    data = human_revision_data()
    data["status"] = "Approved"
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


def test_revision_accepts_superseded_status() -> None:
    data = human_revision_data()
    data["status"] = "Superseded"
    assert HumanMCDARevision.model_validate(data).status == HumanMCDARevisionStatus.SUPERSEDED


def test_revision_rejects_unsupported_calculation_method() -> None:
    data = human_revision_data()
    data["calculation_method"] = "TOPSIS"
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


@pytest.mark.parametrize("field", ["normalization_method", "reviewer_id", "reviewer_role"])
def test_revision_rejects_whitespace_only_text(field: str) -> None:
    data = human_revision_data()
    data[field] = "   \t\n"
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


def test_revision_rejects_naive_timestamp() -> None:
    data = human_revision_data()
    data["created_at_utc"] = datetime(2026, 12, 6, 10, 0)
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


def test_revision_rejects_non_utc_timestamp() -> None:
    data = human_revision_data()
    data["created_at_utc"] = "2026-12-06T10:00:00+01:00"
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


def test_valid_human_revision_criterion() -> None:
    revision_id = uuid4()
    model = HumanRevisionCriterion.model_validate(human_revision_criterion_data(revision_id))
    assert model.weight == Decimal("0.5")


@pytest.mark.parametrize(
    "field",
    ["id", "revision_id", "criterion_key", "name", "description", "direction", "weight", "fixed_minimum", "fixed_maximum", "scale_validity_status"],
)
def test_revision_criterion_rejects_missing_required_fields(field: str) -> None:
    data = human_revision_criterion_data(uuid4())
    data.pop(field)
    with pytest.raises(ValidationError):
        HumanRevisionCriterion.model_validate(data)


@pytest.mark.parametrize("field", ["id", "revision_id"])
def test_revision_criterion_rejects_invalid_uuid(field: str) -> None:
    data = human_revision_criterion_data(uuid4())
    data[field] = "not-a-uuid"
    with pytest.raises(ValidationError):
        HumanRevisionCriterion.model_validate(data)


@pytest.mark.parametrize("field", ["criterion_key", "name", "description", "scale_validity_status"])
def test_revision_criterion_rejects_whitespace_only_text(field: str) -> None:
    data = human_revision_criterion_data(uuid4())
    data[field] = "   \t\n"
    with pytest.raises(ValidationError):
        HumanRevisionCriterion.model_validate(data)


def test_revision_criterion_rejects_invalid_direction() -> None:
    data = human_revision_criterion_data(uuid4())
    data["direction"] = "Neutral"
    with pytest.raises(ValidationError):
        HumanRevisionCriterion.model_validate(data)


def test_revision_criterion_rejects_name_over_200_characters() -> None:
    data = human_revision_criterion_data(uuid4())
    data["name"] = "A" * 201
    with pytest.raises(ValidationError):
        HumanRevisionCriterion.model_validate(data)


@pytest.mark.parametrize("minimum,maximum", [(100, 100), (100, 99), (100, -1)])
def test_revision_criterion_rejects_invalid_fixed_scale(minimum: str, maximum: str) -> None:
    data = human_revision_criterion_data(uuid4())
    data["fixed_minimum"] = str(minimum)
    data["fixed_maximum"] = str(maximum)
    with pytest.raises(ValidationError):
        HumanRevisionCriterion.model_validate(data)


@pytest.mark.parametrize("field", ["weight", "fixed_minimum", "fixed_maximum"])
@pytest.mark.parametrize("value", [1.25, True])
def test_revision_criterion_rejects_float_or_boolean_decimal(field: str, value: object) -> None:
    data = human_revision_criterion_data(uuid4())
    data[field] = value
    with pytest.raises(ValidationError):
        HumanRevisionCriterion.model_validate(data)


def test_revision_criterion_preserves_decimal_precision() -> None:
    data = human_revision_criterion_data(uuid4(), "0.1250")
    data["fixed_minimum"] = "-12.500"
    data["fixed_maximum"] = "88.125"
    model = HumanRevisionCriterion.model_validate(data)
    assert model.weight == Decimal("0.1250")
    assert model.fixed_minimum == Decimal("-12.500")
    assert model.fixed_maximum == Decimal("88.125")


def test_valid_provided_human_revision_score() -> None:
    model = HumanRevisionAlternativeScore.model_validate(human_revision_score_data(uuid4()))
    assert model.revised_score == Decimal("75.125")


@pytest.mark.parametrize(
    "field",
    ["id", "revision_id", "alternative_id", "criterion_key", "missing_score"],
)
def test_revision_score_rejects_missing_required_fields(field: str) -> None:
    data = human_revision_score_data(uuid4())
    data.pop(field)
    with pytest.raises(ValidationError):
        HumanRevisionAlternativeScore.model_validate(data)


@pytest.mark.parametrize("field", ["id", "revision_id", "alternative_id"])
def test_revision_score_rejects_invalid_uuid(field: str) -> None:
    data = human_revision_score_data(uuid4())
    data[field] = "not-a-uuid"
    with pytest.raises(ValidationError):
        HumanRevisionAlternativeScore.model_validate(data)


def test_revision_score_rejects_whitespace_criterion_key() -> None:
    data = human_revision_score_data(uuid4())
    data["criterion_key"] = "   \t\n"
    with pytest.raises(ValidationError):
        HumanRevisionAlternativeScore.model_validate(data)


def test_revision_score_missing_requires_absent_score() -> None:
    data = human_revision_score_data(uuid4())
    data["missing_score"] = True
    data["revised_score"] = None
    model = HumanRevisionAlternativeScore.model_validate(data)
    assert model.revised_score is None


def test_revision_score_missing_rejects_score() -> None:
    data = human_revision_score_data(uuid4())
    data["missing_score"] = True
    with pytest.raises(ValidationError):
        HumanRevisionAlternativeScore.model_validate(data)


def test_revision_score_provided_requires_score() -> None:
    data = human_revision_score_data(uuid4())
    data["missing_score"] = False
    data["revised_score"] = None
    with pytest.raises(ValidationError):
        HumanRevisionAlternativeScore.model_validate(data)


def test_revision_score_rejects_invalid_evidence_uuid() -> None:
    data = human_revision_score_data(uuid4())
    data["evidence_ids"] = ("not-a-uuid",)
    with pytest.raises(ValidationError):
        HumanRevisionAlternativeScore.model_validate(data)


def test_revision_score_preserves_decimal_precision() -> None:
    data = human_revision_score_data(uuid4())
    data["revised_score"] = "75.1250"
    model = HumanRevisionAlternativeScore.model_validate(data)
    assert model.revised_score == Decimal("75.1250")


@pytest.mark.parametrize("value", [75.125, True])
def test_revision_score_rejects_float_or_boolean(value: object) -> None:
    data = human_revision_score_data(uuid4())
    data["revised_score"] = value
    with pytest.raises(ValidationError):
        HumanRevisionAlternativeScore.model_validate(data)


def test_revision_weights_sum_to_one() -> None:
    model = HumanMCDARevision.model_validate(human_revision_data())
    assert sum((criterion.weight for criterion in model.criteria), Decimal("0")) == Decimal("1.0")


def test_revision_rejects_weights_not_summing_to_one() -> None:
    data = human_revision_data()
    data["criteria"][1]["weight"] = "0.5"
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


def test_revision_nested_criterion_revision_id_must_match() -> None:
    data = human_revision_data()
    data["criteria"][0]["revision_id"] = uuid4()
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


def test_revision_nested_score_revision_id_must_match() -> None:
    data = human_revision_data()
    data["alternative_scores"][0]["revision_id"] = uuid4()
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


def test_revision_score_must_reference_nested_criterion_key() -> None:
    data = human_revision_data()
    data["alternative_scores"][0]["criterion_key"] = "unknown-key"
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


def test_revision_duplicate_criterion_ids_rejected() -> None:
    data = human_revision_data()
    duplicate = dict(data["criteria"][0])
    duplicate["criterion_key"] = "duplicate-key"
    data["criteria"] = (data["criteria"][0], duplicate)
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


def test_revision_duplicate_criterion_keys_rejected() -> None:
    data = human_revision_data()
    duplicate = dict(data["criteria"][1])
    duplicate["id"] = uuid4()
    duplicate["criterion_key"] = data["criteria"][0]["criterion_key"]
    data["criteria"] = (data["criteria"][0], duplicate)
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


def test_revision_duplicate_score_keys_rejected() -> None:
    data = human_revision_data()
    duplicate = dict(data["alternative_scores"][0])
    duplicate["id"] = uuid4()
    data["alternative_scores"] = (data["alternative_scores"][0], duplicate)
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


def test_revision_collections_are_immutable() -> None:
    model = HumanMCDARevision.model_validate(human_revision_data())
    assert isinstance(model.criteria, tuple)
    assert isinstance(model.alternative_scores, tuple)


def test_original_proposal_remains_unchanged_after_revision_construction() -> None:
    proposal = MCDAProposal.model_validate(proposal_data())
    original_criteria = proposal.criteria
    original_scores = proposal.alternative_scores

    HumanMCDARevision.model_validate(human_revision_data())

    assert proposal.criteria is original_criteria
    assert proposal.alternative_scores is original_scores


def test_human_revision_rejects_unexpected_field() -> None:
    data = human_revision_data()
    data["approved_by"] = "reviewer-001"
    with pytest.raises(ValidationError):
        HumanMCDARevision.model_validate(data)


APPROVED_HASH = "c" * 64


def approved_criterion_data(criterion_key: str = "market-growth", weight: str = "0.5") -> dict:
    return {
        "criterion_key": criterion_key,
        "name": "Market Growth" if criterion_key == "market-growth" else "Entry Cost",
        "description": "Approved criterion description",
        "direction": "Maximize" if criterion_key == "market-growth" else "Minimize",
        "weight": weight,
        "fixed_minimum": "0",
        "fixed_maximum": "100" if criterion_key == "market-growth" else "1000000",
        "scale_validity_status": "Valid",
    }


def approved_score_data(criterion_key: str = "market-growth", alternative_id: object | None = None) -> dict:
    return {
        "alternative_id": alternative_id or uuid4(),
        "criterion_key": criterion_key,
        "approved_score": "75.125",
        "score_status": "Provided",
        "evidence_ids": (uuid4(),),
        "rationale": "Human-approved score",
    }


def approved_mcda_data() -> dict:
    alternative_one = uuid4()
    alternative_two = uuid4()
    return {
        "id": uuid4(),
        "decision_request_id": uuid4(),
        "source_proposal_id": uuid4(),
        "revision_id": uuid4(),
        "approval_record_id": uuid4(),
        "calculation_method": "WeightedSum",
        "normalization_method": "ApprovedFixedScale0To1",
        "approved_at_utc": "2026-12-06T10:00:00Z",
        "reviewer_id": "reviewer-001",
        "reviewer_role": "DecisionReviewer",
        "input_hash": APPROVED_HASH,
        "status": "Approved",
        "alternative_ids": (alternative_one, alternative_two),
        "criteria": (
            approved_criterion_data("market-growth", "0.4"),
            approved_criterion_data("entry-cost", "0.6"),
        ),
        "alternative_scores": (
            approved_score_data("market-growth", alternative_one),
            approved_score_data("entry-cost", alternative_one),
            approved_score_data("market-growth", alternative_two),
            approved_score_data("entry-cost", alternative_two),
        ),
    }


def test_valid_approved_mcda() -> None:
    model = ApprovedMCDA.model_validate(approved_mcda_data())
    assert model.status == ApprovedMCDAStatus.APPROVED
    assert model.calculation_method == MCDACalculationMethod.WEIGHTED_SUM


def test_valid_approved_mcda_declares_multiple_alternatives() -> None:
    model = ApprovedMCDA.model_validate(approved_mcda_data())
    assert len(model.alternative_ids) == 2
    assert isinstance(model.alternative_ids, tuple)


@pytest.mark.parametrize(
    "field",
    [
        "id", "decision_request_id", "source_proposal_id", "approval_record_id",
        "calculation_method", "normalization_method", "approved_at_utc",
        "reviewer_id", "reviewer_role", "input_hash", "status", "alternative_ids", "criteria",
    ],
)
def test_approved_mcda_rejects_missing_required_fields(field: str) -> None:
    data = approved_mcda_data()
    data.pop(field)
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


@pytest.mark.parametrize("field", ["id", "decision_request_id", "source_proposal_id", "revision_id", "approval_record_id"])
def test_approved_mcda_rejects_invalid_uuid(field: str) -> None:
    data = approved_mcda_data()
    data[field] = "not-a-uuid"
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


@pytest.mark.parametrize("status", ["Approved", "Superseded", "Invalidated"])
def test_approved_mcda_accepts_specified_statuses(status: str) -> None:
    data = approved_mcda_data()
    data["status"] = status
    assert ApprovedMCDA.model_validate(data).status.value == status


def test_approved_mcda_rejects_invalid_status() -> None:
    data = approved_mcda_data()
    data["status"] = "Unknown"
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


def test_approved_mcda_rejects_unsupported_calculation_method() -> None:
    data = approved_mcda_data()
    data["calculation_method"] = "TOPSIS"
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


def test_approved_mcda_accepts_optional_revision_reference() -> None:
    data = approved_mcda_data()
    data["revision_id"] = None
    assert ApprovedMCDA.model_validate(data).revision_id is None


@pytest.mark.parametrize("field", ["reviewer_id", "reviewer_role"])
def test_approved_mcda_rejects_whitespace_only_text(field: str) -> None:
    data = approved_mcda_data()
    data[field] = "   "
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


def test_approved_mcda_rejects_naive_timestamp() -> None:
    data = approved_mcda_data()
    data["approved_at_utc"] = datetime(2026, 12, 6, 10, 0)
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


def test_approved_mcda_rejects_non_utc_timestamp() -> None:
    data = approved_mcda_data()
    data["approved_at_utc"] = "2026-12-06T10:00:00+01:00"
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


@pytest.mark.parametrize("invalid_hash", ["", "g" * 64, "c" * 63])
def test_approved_mcda_rejects_invalid_input_hash(invalid_hash: str) -> None:
    data = approved_mcda_data()
    data["input_hash"] = invalid_hash
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


def test_approved_mcda_accepts_valid_input_hash_format() -> None:
    model = ApprovedMCDA.model_validate(approved_mcda_data())
    assert model.input_hash == APPROVED_HASH


def test_approved_mcda_rejects_unexpected_field() -> None:
    data = approved_mcda_data()
    data["approved_by"] = "reviewer-001"
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


def test_valid_approved_criterion() -> None:
    model = ApprovedMCDACriterion.model_validate(approved_criterion_data())
    assert model.weight == Decimal("0.5")


@pytest.mark.parametrize("field", ["criterion_key", "name", "description", "direction", "weight", "scale_validity_status"])
def test_approved_criterion_rejects_missing_required_fields(field: str) -> None:
    data = approved_criterion_data()
    data.pop(field)
    with pytest.raises(ValidationError):
        ApprovedMCDACriterion.model_validate(data)


@pytest.mark.parametrize("field", ["name", "description", "criterion_key"])
def test_approved_criterion_rejects_whitespace_only_text(field: str) -> None:
    data = approved_criterion_data()
    data[field] = "   "
    with pytest.raises(ValidationError):
        ApprovedMCDACriterion.model_validate(data)


def test_approved_weights_sum_to_one() -> None:
    assert ApprovedMCDA.model_validate(approved_mcda_data())


def test_approved_weights_not_summing_to_one_rejected() -> None:
    data = approved_mcda_data()
    data["criteria"][0]["weight"] = "0.3"
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


def test_duplicate_approved_criterion_keys_rejected() -> None:
    data = approved_mcda_data()
    data["criteria"] = (approved_criterion_data("market-growth", "0.5"), approved_criterion_data("market-growth", "0.5"))
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


def test_valid_provided_approved_score() -> None:
    model = ApprovedAlternativeScore.model_validate(approved_score_data())
    assert model.approved_score == Decimal("75.125")


@pytest.mark.parametrize("field", ["alternative_id", "criterion_key", "score_status"])
def test_approved_score_rejects_missing_required_fields(field: str) -> None:
    data = approved_score_data()
    data.pop(field)
    with pytest.raises(ValidationError):
        ApprovedAlternativeScore.model_validate(data)


def test_approved_score_rejects_invalid_alternative_uuid() -> None:
    data = approved_score_data()
    data["alternative_id"] = "not-a-uuid"
    with pytest.raises(ValidationError):
        ApprovedAlternativeScore.model_validate(data)


def test_approved_score_missing_requires_absent_score() -> None:
    data = approved_score_data()
    data["score_status"] = "Missing"
    data["approved_score"] = None
    model = ApprovedAlternativeScore.model_validate(data)
    assert model.approved_score is None


def test_approved_score_missing_rejects_score() -> None:
    data = approved_score_data()
    data["score_status"] = "Missing"
    with pytest.raises(ValidationError):
        ApprovedAlternativeScore.model_validate(data)


def test_approved_score_provided_requires_score() -> None:
    data = approved_score_data()
    data["approved_score"] = None
    with pytest.raises(ValidationError):
        ApprovedAlternativeScore.model_validate(data)


@pytest.mark.parametrize("value", [1.0, True])
def test_approved_score_rejects_float_or_boolean(value: object) -> None:
    data = approved_score_data()
    data["approved_score"] = value
    with pytest.raises(ValidationError):
        ApprovedAlternativeScore.model_validate(data)


def test_approved_score_must_reference_nested_criterion() -> None:
    data = approved_mcda_data()
    data["alternative_scores"] = (approved_score_data("unknown-criterion"),)
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


def test_duplicate_approved_score_keys_rejected() -> None:
    data = approved_mcda_data()
    score = approved_score_data("market-growth", data["alternative_ids"][0])
    data["alternative_scores"] = (score, {**score})
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


def test_approved_snapshot_collections_are_immutable() -> None:
    model = ApprovedMCDA.model_validate(approved_mcda_data())
    assert isinstance(model.alternative_ids, tuple)
    assert isinstance(model.criteria, tuple)
    assert isinstance(model.alternative_scores, tuple)


def test_approved_snapshot_parent_is_frozen() -> None:
    model = ApprovedMCDA.model_validate(approved_mcda_data())
    with pytest.raises(PydanticFrozenInstanceError):
        model.reviewer_role = "AnotherRole"


def test_approved_normalization_method_accepts_supported_value() -> None:
    data = approved_mcda_data()
    data["normalization_method"] = "ApprovedFixedScale0To1"
    model = ApprovedMCDA.model_validate(data)
    assert model.normalization_method == ApprovedNormalizationMethod.FIXED_SCALE_0_TO_1


def test_approved_normalization_method_rejects_unsupported_value() -> None:
    data = approved_mcda_data()
    data["normalization_method"] = "MinMaxNormalization"
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


@pytest.mark.parametrize("value", ["", "   \t\n"])
def test_approved_normalization_method_rejects_empty_or_whitespace(value: str) -> None:
    data = approved_mcda_data()
    data["normalization_method"] = value
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


@pytest.mark.parametrize("value", [1.0, True])
def test_approved_criterion_weight_rejects_float_or_boolean(value: object) -> None:
    data = approved_mcda_data()
    data["criteria"][0]["weight"] = value
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


def test_approved_mcda_rejects_empty_alternative_ids() -> None:
    data = approved_mcda_data()
    data["alternative_ids"] = ()
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


def test_approved_mcda_rejects_duplicate_alternative_ids() -> None:
    data = approved_mcda_data()
    data["alternative_ids"] = (data["alternative_ids"][0], data["alternative_ids"][0])
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


def test_approved_score_rejects_alternative_outside_alternative_ids() -> None:
    data = approved_mcda_data()
    data["alternative_scores"] = (
        approved_score_data("market-growth", uuid4()),
    )
    with pytest.raises(ValidationError):
        ApprovedMCDA.model_validate(data)


def test_approved_alternative_without_score_records_is_accepted() -> None:
    data = approved_mcda_data()
    blocked_alternative = uuid4()
    data["alternative_ids"] = (*data["alternative_ids"], blocked_alternative)
    model = ApprovedMCDA.model_validate(data)
    assert blocked_alternative in model.alternative_ids


def test_approved_explicit_missing_score_remains_valid() -> None:
    data = approved_mcda_data()
    score = approved_score_data("market-growth", data["alternative_ids"][0])
    score["score_status"] = "Missing"
    score["approved_score"] = None
    data["alternative_scores"] = (score,)
    model = ApprovedMCDA.model_validate(data)
    assert model.alternative_scores[0].score_status == AlternativeScoreStatus.MISSING
    assert model.alternative_scores[0].approved_score is None
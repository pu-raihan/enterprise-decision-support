from datetime import date
from uuid import uuid4

import pytest

from backend.domain.decision import (
    DecisionContext,
    DecisionRequest,
    StrategicAlternative,
)
from backend.integration.decision_core import validate_decision_core


CONTEXT_RELATIONSHIP = "DecisionRequest-to-DecisionContext"
ALTERNATIVE_RELATIONSHIP = "DecisionRequest-to-StrategicAlternative"


def decision_request() -> DecisionRequest:
    return DecisionRequest.model_validate({
        "id": uuid4(),
        "title": "Expand into a target market",
        "category_id": "market_expansion",
        "status": "Draft",
        "created_by": "reviewer-001",
        "created_at_utc": "2026-12-07T12:00:00Z",
        "updated_at_utc": "2026-12-07T12:30:00Z",
        "requested_decision_type": "Market expansion recommendation",
    })


def context(request_id, *, status: str = "Draft", context_id=None, version: int = 1) -> DecisionContext:
    return DecisionContext.model_validate({
        "id": context_id or uuid4(),
        "decision_request_id": request_id,
        "objective": "Choose expansion markets",
        "scope": "European market evaluation",
        "constraints": [],
        "decision_horizon_start": date(2027, 1, 1),
        "decision_horizon_end": date(2027, 12, 31),
        "version": version,
        "status": status,
    })


def alternative(request_id, *, alternative_id=None, status: str = "Proposed") -> StrategicAlternative:
    return StrategicAlternative.model_validate({
        "id": alternative_id or uuid4(),
        "decision_request_id": request_id,
        "name": "Partner-led entry",
        "description": "Enter through an authorised local partner.",
        "status": status,
        "source_type": "HumanProposed",
        "created_at_utc": "2026-12-07T12:00:00Z",
    })


def issue_types(report):
    return [(issue.relationship, issue.target_entity_id, issue.explanation) for issue in report.issues]


def test_valid_draft_context_and_one_alternative() -> None:
    request = decision_request()
    report = validate_decision_core(
        request,
        (context(request.id),),
        (alternative(request.id),),
    )
    assert report.is_valid is True


def test_valid_active_context_and_multiple_alternatives() -> None:
    request = decision_request()
    report = validate_decision_core(
        request,
        (context(request.id, status="Active"),),
        (alternative(request.id), alternative(request.id)),
    )
    assert report.is_valid is True


def test_valid_historical_superseded_contexts_and_active_context() -> None:
    request = decision_request()
    report = validate_decision_core(
        request,
        (
            context(request.id, status="Superseded", version=1),
            context(request.id, status="Superseded", version=2),
            context(request.id, status="Active", version=3),
        ),
        (alternative(request.id),),
    )
    assert report.is_valid is True


def test_valid_multiple_draft_contexts_without_active() -> None:
    request = decision_request()
    report = validate_decision_core(
        request,
        (context(request.id, status="Draft", version=1), context(request.id, status="Draft", version=2)),
        (alternative(request.id),),
    )
    assert report.is_valid is True


def test_valid_multiple_unique_alternatives() -> None:
    request = decision_request()
    report = validate_decision_core(
        request,
        (context(request.id),),
        (alternative(request.id), alternative(request.id), alternative(request.id)),
    )
    assert report.is_valid is True


def test_valid_optional_fields() -> None:
    request = decision_request()
    context_model = context(request.id)
    context_model = context_model.model_copy(update={"stakeholders": None, "data_cutoff_at_utc": None})
    alternative_model = alternative(request.id)
    report = validate_decision_core(request, (context_model,), (alternative_model,))
    assert report.is_valid is True


def test_empty_context_collection() -> None:
    request = decision_request()
    report = validate_decision_core(request, (), (alternative(request.id),))

    assert report.is_valid is False
    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == CONTEXT_RELATIONSHIP
    assert issue.source_entity_id == request.id
    assert issue.target_entity_type == "DecisionContext"
    assert issue.target_entity_id is None


def test_one_context_referencing_another_request() -> None:
    request = decision_request()
    mismatched = context(uuid4())
    report = validate_decision_core(request, (mismatched,), (alternative(request.id),))

    mismatches = [issue for issue in report.issues if issue.target_entity_id == mismatched.id]
    assert len(mismatches) == 1
    assert mismatches[0].relationship == CONTEXT_RELATIONSHIP


def test_multiple_contexts_referencing_different_requests() -> None:
    request = decision_request()
    mismatched_one = context(uuid4())
    mismatched_two = context(uuid4())
    report = validate_decision_core(request, (mismatched_one, mismatched_two), (alternative(request.id),))

    mismatch_ids = [issue.target_entity_id for issue in report.issues if issue.relationship == CONTEXT_RELATIONSHIP and issue.target_entity_id is not None]
    assert mismatched_one.id in mismatch_ids
    assert mismatched_two.id in mismatch_ids


def test_duplicate_context_id_once() -> None:
    request = decision_request()
    duplicated_id = uuid4()
    contexts = (
        context(request.id, context_id=duplicated_id),
        context(request.id, context_id=duplicated_id),
    )
    report = validate_decision_core(request, contexts, (alternative(request.id),))

    duplicate_issues = [issue for issue in report.issues if issue.target_entity_id == duplicated_id and "same context ID" in issue.explanation]
    assert len(duplicate_issues) == 1


def test_context_id_three_times_still_once() -> None:
    request = decision_request()
    duplicated_id = uuid4()
    contexts = tuple(context(request.id, context_id=duplicated_id) for _ in range(3))
    report = validate_decision_core(request, contexts, (alternative(request.id),))

    duplicate_issues = [issue for issue in report.issues if "same context ID" in issue.explanation]
    assert len(duplicate_issues) == 1


def test_two_matching_active_contexts() -> None:
    request = decision_request()
    first = context(request.id, status="Active")
    second = context(request.id, status="Active")
    report = validate_decision_core(request, (first, second), (alternative(request.id),))

    active_issues = [issue for issue in report.issues if "Multiple active" in issue.explanation]
    assert len(active_issues) == 1
    assert active_issues[0].target_entity_id == second.id


def test_multiple_active_contexts_plus_unrelated_contexts() -> None:
    request = decision_request()
    unrelated = context(uuid4(), status="Active")
    first = context(request.id, status="Active")
    second = context(request.id, status="Active")
    report = validate_decision_core(request, (unrelated, first, second), (alternative(request.id),))

    active_issues = [issue for issue in report.issues if "Multiple active" in issue.explanation]
    assert len(active_issues) == 1


def test_empty_alternative_collection() -> None:
    request = decision_request()
    report = validate_decision_core(request, (context(request.id),), ())

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == ALTERNATIVE_RELATIONSHIP
    assert issue.target_entity_id is None


def test_one_alternative_referencing_another_request() -> None:
    request = decision_request()
    mismatched = alternative(uuid4())
    report = validate_decision_core(request, (context(request.id),), (mismatched,))

    assert report.is_valid is False
    issue = next(issue for issue in report.issues if issue.target_entity_id == mismatched.id)
    assert issue.relationship == ALTERNATIVE_RELATIONSHIP


def test_multiple_alternatives_referencing_different_requests() -> None:
    request = decision_request()
    mismatched_one = alternative(uuid4())
    mismatched_two = alternative(uuid4())
    report = validate_decision_core(request, (context(request.id),), (mismatched_one, mismatched_two))

    mismatches = [issue for issue in report.issues if issue.relationship == ALTERNATIVE_RELATIONSHIP]
    assert len(mismatches) == 3


def test_duplicate_alternative_id_once() -> None:
    request = decision_request()
    duplicated_id = uuid4()
    alternatives = (
        alternative(request.id, alternative_id=duplicated_id),
        alternative(request.id, alternative_id=duplicated_id),
    )
    report = validate_decision_core(request, (context(request.id),), alternatives)

    duplicate_issues = [issue for issue in report.issues if "same alternative ID" in issue.explanation]
    assert len(duplicate_issues) == 1


def test_alternative_id_three_times_still_once() -> None:
    request = decision_request()
    duplicated_id = uuid4()
    alternatives = tuple(alternative(request.id, alternative_id=duplicated_id) for _ in range(3))
    report = validate_decision_core(request, (context(request.id),), alternatives)

    duplicate_issues = [issue for issue in report.issues if "same alternative ID" in issue.explanation]
    assert len(duplicate_issues) == 1


def test_missing_context_and_missing_alternative() -> None:
    request = decision_request()
    report = validate_decision_core(request, (), ())

    assert len(report.issues) == 2
    assert report.issues[0].relationship == CONTEXT_RELATIONSHIP
    assert report.issues[1].relationship == ALTERNATIVE_RELATIONSHIP


def test_context_ownership_mismatch_and_missing_matching_context() -> None:
    request = decision_request()
    mismatched = context(uuid4())
    report = validate_decision_core(request, (mismatched,), (alternative(request.id),))

    context_issues = [issue for issue in report.issues if issue.relationship == CONTEXT_RELATIONSHIP]
    assert len(context_issues) == 2


def test_alternative_ownership_mismatch_and_missing_matching_alternative() -> None:
    request = decision_request()
    mismatched = alternative(uuid4())
    report = validate_decision_core(request, (context(request.id),), (mismatched,))

    alternative_issues = [issue for issue in report.issues if issue.relationship == ALTERNATIVE_RELATIONSHIP]
    assert len(alternative_issues) == 2


def test_context_and_alternative_ownership_mismatches_together() -> None:
    request = decision_request()
    mismatched_context = context(uuid4())
    mismatched_alternative = alternative(uuid4())
    report = validate_decision_core(request, (mismatched_context,), (mismatched_alternative,))

    assert len(report.issues) == 4


def test_duplicate_context_and_alternative_ids_together() -> None:
    request = decision_request()
    context_id = uuid4()
    alternative_id = uuid4()
    report = validate_decision_core(
        request,
        (context(request.id, context_id=context_id), context(request.id, context_id=context_id)),
        (alternative(request.id, alternative_id=alternative_id), alternative(request.id, alternative_id=alternative_id)),
    )

    duplicate_issues = [issue for issue in report.issues if "same " in issue.explanation]
    assert len(duplicate_issues) == 2


def test_multiple_active_contexts_plus_alternative_ownership_mismatch() -> None:
    request = decision_request()
    mismatched_alternative = alternative(uuid4())
    report = validate_decision_core(
        request,
        (context(request.id, status="Active"), context(request.id, status="Active")),
        (mismatched_alternative,),
    )

    assert len(report.issues) == 3


def test_several_independent_errors_accumulate() -> None:
    request = decision_request()
    duplicate_context_id = uuid4()
    duplicate_alternative_id = uuid4()
    mismatched_context = context(uuid4())
    mismatched_alternative = alternative(uuid4())
    report = validate_decision_core(
        request,
        (
            context(request.id, status="Active", context_id=duplicate_context_id),
            context(request.id, status="Active", context_id=duplicate_context_id),
            mismatched_context,
        ),
        (
            alternative(request.id, alternative_id=duplicate_alternative_id),
            alternative(request.id, alternative_id=duplicate_alternative_id),
            mismatched_alternative,
        ),
    )

    assert report.is_valid is False
    assert len(report.issues) == 5


def test_supplied_tuples_and_entities_are_not_mutated() -> None:
    request = decision_request()
    context_model = context(request.id)
    alternative_model = alternative(request.id)
    contexts = (context_model,)
    alternatives = (alternative_model,)

    original_context_ids = tuple(item.id for item in contexts)
    original_alternative_ids = tuple(item.id for item in alternatives)
    validate_decision_core(request, contexts, alternatives)

    assert tuple(item.id for item in contexts) == original_context_ids
    assert tuple(item.id for item in alternatives) == original_alternative_ids
    assert contexts[0] is context_model
    assert alternatives[0] is alternative_model


def test_repeated_calls_produce_equivalent_deterministic_reports() -> None:
    request = decision_request()
    contexts = (context(uuid4()), context(request.id), context(uuid4()))
    alternatives = (alternative(uuid4()), alternative(request.id), alternative(uuid4()))

    first = validate_decision_core(request, contexts, alternatives)
    second = validate_decision_core(request, contexts, alternatives)

    assert first == second

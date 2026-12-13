from datetime import date
from uuid import uuid4

import pytest

from backend.application.validation_service import (
    AggregateValidationService,
    DecisionRequestAggregateInput,
)
from backend.domain.decision import DecisionContext, DecisionRequest, RiskRecord, StrategicAlternative
from backend.tests.domain.test_decision_core_integration import context
from backend.tests.domain.test_market_expansion_integration import (
    assumption as market_assumption,
    competitor as competitor_observation,
    details as market_details,
    entry_cost,
    evidence as market_evidence,
    partnership,
    target as target_market,
)
from backend.tests.domain.test_mcda_provenance_integration import (
    complete_graph as mcda_complete_graph,
)
from backend.tests.domain.test_recommendation_decision_integration import (
    final_decision,
    recommendation,
)


SERVICE = AggregateValidationService()


def investment_request() -> DecisionRequest:
    return DecisionRequest.model_validate({
        "id": uuid4(),
        "title": "Choose an investment",
        "category_id": "investment_selection",
        "status": "Draft",
        "created_by": "reviewer-001",
        "created_at_utc": "2026-12-13T12:00:00Z",
        "updated_at_utc": "2026-12-13T12:30:00Z",
        "requested_decision_type": "Investment selection",
    })


def complete_valid_aggregate() -> DecisionRequestAggregateInput:
    mcda_graph = mcda_complete_graph()
    request = mcda_graph["request"]
    alternatives = mcda_graph["alternatives"]
    workflows = mcda_graph["workflows"]
    agents = mcda_graph["agents"]
    approvals = mcda_graph["approvals"]

    evidence_record = market_evidence(request.id)
    details_record = market_details(request.id)
    target_record = target_market(details_record.id, evidence_ids=(evidence_record.id,),)
    assumption_record = market_assumption(
        details_record.id,
        target_id=target_record.id,
        evidence_ids=(evidence_record.id,),
    )

    recommendation_record = recommendation(
        request.id,
        workflows[0].id,
        alternative_id=alternatives[0].id,
        mcda_result_id=mcda_graph["results"][0].id,
        evidence_ids=(evidence_record.id,),
        approval_id=approvals[0].id,
    )
    final_decision_record = final_decision(
        request.id,
        approvals[1].id,
        recommendation_id=recommendation_record.id,
        alternative_id=alternatives[0].id,
    )

    return DecisionRequestAggregateInput(
        request=request,
        contexts=(context(request.id, status="Active"),),
        alternatives=alternatives,
        evidence_records=(evidence_record,),
        risks=(),
        workflows=workflows,
        agents=agents,
        tool_calls=(),
        approvals=approvals,
        market_expansion_details=(details_record,),
        target_markets=(target_record,),
        market_assumptions=(assumption_record,),
        competitor_observations=(
            competitor_observation(target_record.id, evidence_ids=(evidence_record.id,),),
        ),
        partnerships=(
            partnership(target_record.id, evidence_ids=(evidence_record.id,),),
        ),
        entry_costs=(
            entry_cost(target_record.id, evidence_ids=(evidence_record.id,),),
        ),
        mcda_proposals=mcda_graph["proposals"],
        mcda_revisions=mcda_graph["revisions"],
        approved_mcdas=mcda_graph["approved"],
        mcda_results=mcda_graph["results"],
        recommendations=(recommendation_record,),
        final_decisions=(final_decision_record,),
    )


def test_complete_valid_aggregate() -> None:
    aggregate = complete_valid_aggregate()

    report = SERVICE.validate(aggregate)

    assert report.is_valid is True
    assert report.issues == ()


def test_aggregate_with_empty_optional_collections_is_valid() -> None:
    request = investment_request()
    alternative = StrategicAlternative.model_validate({
        "id": uuid4(),
        "decision_request_id": request.id,
        "name": "Alternative A",
        "description": "First investment option.",
        "status": "Proposed",
        "source_type": "HumanProposed",
        "source_execution_id": None,
        "created_at_utc": "2026-12-13T12:00:00Z",
    })
    aggregate = DecisionRequestAggregateInput(
        request=request,
        contexts=(context(request.id, status="Active"),),
        alternatives=(alternative,),
    )

    report = SERVICE.validate(aggregate)

    assert report.is_valid is True


def test_multiple_independent_issues_are_aggregated() -> None:
    request = investment_request()
    foreign_request_id = uuid4()
    foreign_context = DecisionContext.model_validate({
        "id": uuid4(),
        "decision_request_id": foreign_request_id,
        "objective": "Foreign objective",
        "scope": "Foreign scope",
        "constraints": [],
        "decision_horizon_start": date(2027, 1, 1),
        "decision_horizon_end": date(2027, 12, 31),
        "version": 1,
        "status": "Draft",
    })
    foreign_evidence = market_evidence(foreign_request_id)
    foreign_risk = RiskRecord.model_validate({
        "id": uuid4(),
        "decision_request_id": foreign_request_id,
        "title": "Foreign risk",
        "description": "Risk outside the aggregate request.",
        "category": "Operational",
        "probability_state": "Assessed",
        "impact_state": "Assessed",
        "probability_assessment": "Medium",
        "impact_assessment": "High",
        "confidence": "Medium",
        "assessment_basis": "Test fixture",
        "status": "Assessed",
        "created_by": "risk-agent-01",
        "created_at_utc": "2026-12-13T12:00:00Z",
    })
    aggregate = DecisionRequestAggregateInput(
        request=request,
        contexts=(foreign_context,),
        evidence_records=(foreign_evidence,),
        risks=(foreign_risk,),
    )

    report = SERVICE.validate(aggregate)

    relationships = tuple(issue.relationship for issue in report.issues)
    assert relationships == (
        "DecisionRequest-to-DecisionContext",
        "DecisionRequest-to-DecisionContext",
        "DecisionRequest-to-StrategicAlternative",
        "DecisionRequest-to-EvidenceRecord",
        "DecisionRequest-to-RiskRecord",
    )


def test_validator_execution_order_is_deterministic_across_domains() -> None:
    aggregate = DecisionRequestAggregateInput(request=investment_request())

    first = SERVICE.validate(aggregate)
    second = SERVICE.validate(aggregate)

    assert first == second
    assert tuple(issue.relationship for issue in first.issues) == (
        "DecisionRequest-to-DecisionContext",
        "DecisionRequest-to-StrategicAlternative",
    )


def test_no_duplicate_issues_are_added_by_the_service() -> None:
    aggregate = complete_valid_aggregate()
    aggregate = aggregate.model_copy(update={"contexts": ()})

    report = SERVICE.validate(aggregate)

    assert sum(
        issue.relationship == "DecisionRequest-to-DecisionContext"
        for issue in report.issues
    ) == 1


def test_input_is_immutable_and_collections_remain_unmodified() -> None:
    aggregate = complete_valid_aggregate()
    original_dump = aggregate.model_dump()

    first = SERVICE.validate(aggregate)
    second = SERVICE.validate(aggregate)

    assert aggregate.model_dump() == original_dump
    assert first == second
    with pytest.raises(ValueError):
        aggregate.contexts = ()


def test_market_expansion_collections_are_passed_to_the_service() -> None:
    aggregate = complete_valid_aggregate()

    report = SERVICE.validate(aggregate)

    assert report.is_valid is True


def test_mcda_collections_are_passed_to_the_service() -> None:
    aggregate = complete_valid_aggregate()

    report = SERVICE.validate(aggregate)

    assert report.is_valid is True
    assert len(aggregate.mcda_proposals) == 1
    assert len(aggregate.mcda_revisions) == 1
    assert len(aggregate.approved_mcdas) == 1
    assert len(aggregate.mcda_results) == 1


def test_service_preserves_invalid_reports_without_replacing_them() -> None:
    request = investment_request()
    aggregate = DecisionRequestAggregateInput(
        request=request,
        contexts=(context(uuid4()),),
        alternatives=(),
    )

    report = SERVICE.validate(aggregate)

    assert report.is_valid is False
    assert len(report.issues) > 0

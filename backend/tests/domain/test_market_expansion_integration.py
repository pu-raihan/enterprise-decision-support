from datetime import date
from uuid import uuid4

import pytest

from backend.domain.common import DataQualityAssessment
from backend.domain.decision import DecisionRequest
from backend.domain.evidence import EvidenceRecord
from backend.domain.market_expansion import (
    CompetitorObservation,
    EntryCostReference,
    EstimatedEntryCost,
    MarketAssumption,
    MarketExpansionDetails,
    PartnershipInformation,
    TargetMarket,
)
from backend.integration.market_expansion import (
    ASSUMPTION_EVIDENCE,
    ASSUMPTION_TARGET_MARKET,
    COMPETITOR_EVIDENCE,
    DETAILS_ASSUMPTION,
    DETAILS_TARGET_MARKET,
    ENTRY_COST_EVIDENCE,
    PARTNERSHIP_EVIDENCE,
    REQUEST_DETAILS,
    TARGET_COMPETITOR,
    TARGET_ENTRY_COST,
    TARGET_EVIDENCE,
    TARGET_PARTNERSHIP,
    validate_market_expansion,
)


VALID_HASH = "a" * 64


def decision_request(category_id: str = "market_expansion") -> DecisionRequest:
    return DecisionRequest.model_validate({
        "id": uuid4(),
        "title": "Expand into a target market",
        "category_id": category_id,
        "status": "Draft",
        "created_by": "reviewer-001",
        "created_at_utc": "2026-12-09T12:00:00Z",
        "updated_at_utc": "2026-12-09T12:30:00Z",
        "requested_decision_type": "Market expansion recommendation",
    })


def details(request_id, *, details_id=None) -> MarketExpansionDetails:
    return MarketExpansionDetails.model_validate({
        "id": details_id or uuid4(),
        "decision_request_id": request_id,
        "category_id": "market_expansion",
        "expansion_objective": "Evaluate expansion into European markets.",
        "created_at_utc": "2026-12-09T10:00:00Z",
        "updated_at_utc": "2026-12-09T10:30:00Z",
    })


def target(details_id, *, target_id=None, evidence_ids=None) -> TargetMarket:
    return TargetMarket.model_validate({
        "id": target_id or uuid4(),
        "market_expansion_details_id": details_id,
        "market_name": "France",
        "customer_segment": "Enterprise manufacturing",
        "source_evidence_ids": evidence_ids,
        "status": "Candidate",
    })


def assumption(details_id, *, target_id=None, assumption_id=None, evidence_ids=None) -> MarketAssumption:
    return MarketAssumption.model_validate({
        "id": assumption_id or uuid4(),
        "market_expansion_details_id": details_id,
        "target_market_id": target_id,
        "description": "Market growth remains stable.",
        "evidence_ids": evidence_ids,
        "review_status": "Unreviewed",
        "created_at_utc": "2026-12-09T10:00:00Z",
    })


def competitor(target_id, *, competitor_id=None, evidence_ids=None) -> CompetitorObservation:
    return CompetitorObservation.model_validate({
        "id": competitor_id or uuid4(),
        "target_market_id": target_id,
        "competitor_name": "Example Competitor",
        "observation": "Strong local distribution presence.",
        "evidence_ids": evidence_ids,
        "status": "Current",
    })


def partnership(target_id, *, partnership_id=None, evidence_ids=None) -> PartnershipInformation:
    return PartnershipInformation.model_validate({
        "id": partnership_id or uuid4(),
        "target_market_id": target_id,
        "partner_name": "Example Partner",
        "partner_type": "Distributor",
        "relationship_status": "Candidate",
        "evidence_ids": evidence_ids,
    })


def entry_cost(target_id, *, cost_id=None, evidence_ids=None, calculated_from=None) -> EstimatedEntryCost:
    return EstimatedEntryCost.model_validate({
        "id": cost_id or uuid4(),
        "target_market_id": target_id,
        "cost_category": "Setup",
        "estimated_amount": "250000.00",
        "currency_code": "EUR",
        "calculation_method": "explicit-estimate",
        "evidence_ids": evidence_ids,
        "calculated_from": calculated_from,
        "status": "Draft",
    })


def evidence(request_id, *, evidence_id=None) -> EvidenceRecord:
    return EvidenceRecord.model_validate({
        "id": evidence_id or uuid4(),
        "decision_request_id": request_id,
        "evidence_type": "RetrievedFact",
        "source_type": "authorised_erp",
        "source_reference": "ERP/SALES/2026-Q3",
        "source_name": "Enterprise Sales ERP",
        "source_owner": "Enterprise Data Team",
        "is_authorised": True,
        "authorisation_reference": "governance://approval/evidence-001",
        "content_hash": VALID_HASH,
        "observed_at_utc": "2026-12-09T10:00:00Z",
        "retrieved_at_utc": "2026-12-09T10:05:00Z",
        "reporting_period_start": date(2026, 7, 1),
        "reporting_period_end": date(2026, 9, 30),
        "payload": {"market_size": 125000, "currency": "EUR"},
        "data_quality": DataQualityAssessment(
            assessed_dimensions=frozenset(),
            assessment_basis="No formal scoring scale is defined.",
        ),
        "confidence": "Medium",
        "sensitivity": "Internal",
        "created_by": "reviewer-001",
        "created_at_utc": "2026-12-09T10:10:00Z",
        "supersedes_id": None,
        "status": "Current",
    })


def run(request, *, details=(), targets=(), assumptions=(), competitors=(), partnerships=(), costs=(), evidence_records=()):
    return validate_market_expansion(
        request,
        details,
        targets,
        assumptions,
        competitors,
        partnerships,
        costs,
        evidence_records,
    )


def complete_graph():
    request = decision_request()
    evidence_record = evidence(request.id)
    details_record = details(request.id)
    target_record = target(details_record.id, evidence_ids=(evidence_record.id,))
    return {
        "request": request,
        "details": (details_record,),
        "targets": (target_record,),
        "assumptions": (
            assumption(details_record.id, evidence_ids=(evidence_record.id,)),
            assumption(details_record.id, target_id=target_record.id),
        ),
        "competitors": (competitor(target_record.id, evidence_ids=(evidence_record.id,)),),
        "partnerships": (partnership(target_record.id, evidence_ids=(evidence_record.id,)),),
        "costs": (
            entry_cost(
                target_record.id,
                evidence_ids=(evidence_record.id,),
                calculated_from=(EntryCostReference(evidence_id=evidence_record.id),),
            ),
        ),
        "evidence_records": (evidence_record,),
    }


# --- Valid graphs and empty collections -----------------------------------


def test_complete_valid_graph_has_no_issues() -> None:
    report = run(**complete_graph())
    assert report.is_valid is True
    assert report.issues == ()


def test_empty_collections_for_non_market_expansion_request_are_valid() -> None:
    report = run(decision_request("investment_selection"))
    assert report.is_valid is True


def test_market_expansion_request_without_details_is_reported() -> None:
    request = decision_request()
    report = run(request)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == REQUEST_DETAILS
    assert issue.source_entity_type == "DecisionRequest"
    assert issue.source_entity_id == request.id
    assert issue.target_entity_type == "MarketExpansionDetails"
    assert issue.target_entity_id is None
    assert issue.explanation == (
        "A market-expansion decision request requires market-expansion details belonging to the supplied request."
    )


def test_optional_children_and_evidence_may_be_omitted() -> None:
    request = decision_request()
    details_record = details(request.id)
    target_record = target(details_record.id)
    report = run(request, details=(details_record,), targets=(target_record,))
    assert report.is_valid is True


def test_request_level_assumption_without_target_market_is_valid() -> None:
    request = decision_request()
    details_record = details(request.id)
    report = run(
        request,
        details=(details_record,),
        targets=(target(details_record.id),),
        assumptions=(assumption(details_record.id, target_id=None),),
    )
    assert report.is_valid is True


def test_multiple_target_markets_and_children_are_valid() -> None:
    request = decision_request()
    details_record = details(request.id)
    first = target(details_record.id)
    second = target(details_record.id)
    report = run(
        request,
        details=(details_record,),
        targets=(first, second),
        competitors=(competitor(first.id), competitor(first.id), competitor(second.id)),
        partnerships=(partnership(first.id), partnership(second.id)),
        costs=(entry_cost(first.id), entry_cost(second.id)),
    )
    assert report.is_valid is True


# --- Request-to-details ---------------------------------------------------


def test_details_for_different_request_are_reported_with_required_issue() -> None:
    request = decision_request()
    other_details = details(uuid4())
    other_target = target(other_details.id)
    report = run(request, details=(other_details,), targets=(other_target,))

    assert [(issue.relationship, issue.source_entity_type, issue.target_entity_type) for issue in report.issues] == [
        (REQUEST_DETAILS, "DecisionRequest", "MarketExpansionDetails"),
        (REQUEST_DETAILS, "DecisionRequest", "MarketExpansionDetails"),
        (DETAILS_TARGET_MARKET, "TargetMarket", "MarketExpansionDetails"),
    ]
    assert report.issues[0].source_entity_id == request.id
    assert report.issues[0].target_entity_id == other_details.id
    assert report.issues[0].explanation == "The market-expansion details reference a different decision request."
    assert report.issues[1].target_entity_id is None
    assert report.issues[2].source_entity_id == other_target.id
    assert report.issues[2].target_entity_id == other_details.id
    assert report.issues[2].explanation == (
        "The target market references market-expansion details outside the supplied request's scope."
    )


def test_duplicate_details_ids_are_reported_once_in_first_occurrence_order() -> None:
    request = decision_request()
    first_id = uuid4()
    second_id = uuid4()
    records = (
        details(request.id, details_id=second_id),
        details(request.id, details_id=first_id),
        details(request.id, details_id=second_id),
        details(request.id, details_id=first_id),
        details(request.id, details_id=second_id),
    )
    report = run(request, details=records, targets=(target(second_id), target(first_id)))

    duplicates = [
        issue for issue in report.issues
        if issue.explanation == "Multiple supplied market-expansion details use the same details ID."
    ]
    assert [issue.target_entity_id for issue in duplicates] == [second_id, first_id]
    assert all(issue.relationship == REQUEST_DETAILS for issue in duplicates)
    assert all(issue.source_entity_id == request.id for issue in duplicates)


def test_multiple_distinct_details_for_one_request_are_reported() -> None:
    request = decision_request()
    first = details(request.id)
    second = details(request.id)
    third = details(request.id)
    report = run(
        request,
        details=(first, second, third),
        targets=(target(first.id), target(second.id), target(third.id)),
    )

    assert len(report.issues) == 2
    assert [issue.target_entity_id for issue in report.issues] == [second.id, third.id]
    for issue in report.issues:
        assert issue.relationship == REQUEST_DETAILS
        assert issue.source_entity_type == "DecisionRequest"
        assert issue.explanation == "Multiple market-expansion details belong to the supplied decision request."


def test_details_category_mismatch_with_request_category() -> None:
    request = decision_request("investment_selection")
    details_record = details(request.id)
    report = run(request, details=(details_record,), targets=(target(details_record.id),))

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == REQUEST_DETAILS
    assert issue.source_entity_id == request.id
    assert issue.target_entity_id == details_record.id
    assert issue.explanation == "The market-expansion details category differs from the decision request category."


# --- Details-to-target-market ---------------------------------------------


def test_details_without_target_markets_are_reported() -> None:
    request = decision_request()
    details_record = details(request.id)
    report = run(request, details=(details_record,))

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == DETAILS_TARGET_MARKET
    assert issue.source_entity_type == "MarketExpansionDetails"
    assert issue.source_entity_id == details_record.id
    assert issue.target_entity_type == "TargetMarket"
    assert issue.target_entity_id is None
    assert issue.explanation == "Market-expansion details require at least one supplied target market."


def test_target_market_for_another_details_does_not_satisfy_cardinality() -> None:
    request = decision_request()
    details_record = details(request.id)
    stray_details_id = uuid4()
    stray = target(stray_details_id)
    report = run(request, details=(details_record,), targets=(stray,))

    assert [issue.relationship for issue in report.issues] == [DETAILS_TARGET_MARKET, DETAILS_TARGET_MARKET]
    assert report.issues[0].source_entity_type == "TargetMarket"
    assert report.issues[0].source_entity_id == stray.id
    assert report.issues[0].target_entity_type == "MarketExpansionDetails"
    assert report.issues[0].target_entity_id == stray_details_id
    assert report.issues[0].explanation == (
        "The target market references market-expansion details absent from the supplied details collection."
    )
    assert report.issues[1].source_entity_id == details_record.id
    assert report.issues[1].target_entity_id is None


def test_multiple_unresolved_target_market_details_keep_input_order() -> None:
    request = decision_request()
    details_record = details(request.id)
    valid_target = target(details_record.id)
    first_stray = target(uuid4())
    second_stray = target(uuid4())
    report = run(request, details=(details_record,), targets=(first_stray, valid_target, second_stray))

    assert [issue.source_entity_id for issue in report.issues] == [first_stray.id, second_stray.id]


def test_duplicate_target_market_ids_are_reported_once_with_details_as_source() -> None:
    request = decision_request()
    details_record = details(request.id)
    duplicate_id = uuid4()
    first = target(details_record.id, target_id=duplicate_id)
    second = target(details_record.id, target_id=duplicate_id)
    third = target(details_record.id, target_id=duplicate_id)
    report = run(request, details=(details_record,), targets=(first, second, third))

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == DETAILS_TARGET_MARKET
    assert issue.source_entity_type == "MarketExpansionDetails"
    assert issue.source_entity_id == details_record.id
    assert issue.target_entity_type == "TargetMarket"
    assert issue.target_entity_id == duplicate_id
    assert issue.explanation == "Multiple supplied target markets use the same target-market ID."


def test_duplicate_target_ids_keep_first_occurrence_order() -> None:
    request = decision_request()
    details_record = details(request.id)
    first_id = uuid4()
    second_id = uuid4()
    targets = (
        target(details_record.id, target_id=second_id),
        target(details_record.id, target_id=first_id),
        target(details_record.id, target_id=second_id),
        target(details_record.id, target_id=first_id),
    )
    report = run(request, details=(details_record,), targets=targets)
    assert [issue.target_entity_id for issue in report.issues] == [second_id, first_id]


def test_duplicate_target_lookup_uses_first_occurrence_for_assumption_ownership() -> None:
    request = decision_request()
    details_record = details(request.id)
    other_details = details(request.id)
    duplicate_id = uuid4()
    first = target(details_record.id, target_id=duplicate_id)
    second = target(other_details.id, target_id=duplicate_id)
    matching_assumption = assumption(details_record.id, target_id=duplicate_id)
    report = run(
        request,
        details=(details_record, other_details),
        targets=(first, second),
        assumptions=(matching_assumption,),
    )

    # Only duplicate-ID and multiple-details issues; the assumption resolves to the first target.
    assert all(issue.relationship != ASSUMPTION_TARGET_MARKET for issue in report.issues)


def test_duplicate_details_lookup_uses_first_occurrence_for_scope() -> None:
    request = decision_request()
    duplicate_id = uuid4()
    in_scope = details(request.id, details_id=duplicate_id)
    out_of_scope = details(uuid4(), details_id=duplicate_id)
    child = target(duplicate_id)
    report = run(request, details=(in_scope, out_of_scope), targets=(child,))

    assert all(issue.relationship != DETAILS_TARGET_MARKET for issue in report.issues)

    reversed_report = run(request, details=(out_of_scope, in_scope), targets=(child,))
    assert any(
        issue.relationship == DETAILS_TARGET_MARKET
        and issue.source_entity_id == child.id
        and issue.explanation.endswith("outside the supplied request's scope.")
        for issue in reversed_report.issues
    )


# --- Details/assumption and assumption/target-market -----------------------


def test_assumption_with_unresolved_details() -> None:
    request = decision_request()
    details_record = details(request.id)
    missing_details_id = uuid4()
    record = assumption(missing_details_id)
    report = run(request, details=(details_record,), targets=(target(details_record.id),), assumptions=(record,))

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == DETAILS_ASSUMPTION
    assert issue.source_entity_type == "MarketAssumption"
    assert issue.source_entity_id == record.id
    assert issue.target_entity_type == "MarketExpansionDetails"
    assert issue.target_entity_id == missing_details_id
    assert issue.explanation == (
        "The market assumption references market-expansion details absent from the supplied details collection."
    )


def test_assumption_with_details_outside_request_scope() -> None:
    request = decision_request()
    details_record = details(request.id)
    other_details = details(uuid4())
    record = assumption(other_details.id)
    report = run(
        request,
        details=(details_record, other_details),
        targets=(target(details_record.id), target(other_details.id)),
        assumptions=(record,),
    )

    relationships = [issue.relationship for issue in report.issues]
    assert relationships.count(DETAILS_ASSUMPTION) == 1
    issue = next(issue for issue in report.issues if issue.relationship == DETAILS_ASSUMPTION)
    assert issue.source_entity_id == record.id
    assert issue.target_entity_id == other_details.id
    assert issue.explanation == (
        "The market assumption references market-expansion details outside the supplied request's scope."
    )


def test_assumption_with_unresolved_target_market() -> None:
    request = decision_request()
    details_record = details(request.id)
    missing_target_id = uuid4()
    record = assumption(details_record.id, target_id=missing_target_id)
    report = run(request, details=(details_record,), targets=(target(details_record.id),), assumptions=(record,))

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == ASSUMPTION_TARGET_MARKET
    assert issue.source_entity_type == "MarketAssumption"
    assert issue.source_entity_id == record.id
    assert issue.target_entity_type == "TargetMarket"
    assert issue.target_entity_id == missing_target_id
    assert issue.explanation == (
        "The market assumption references a target market absent from the supplied target-market collection."
    )


def test_assumption_and_target_market_reference_different_details() -> None:
    request = decision_request()
    first_details = details(request.id)
    second_details = details(uuid4())
    first_target = target(first_details.id)
    second_target = target(second_details.id)
    record = assumption(first_details.id, target_id=second_target.id)
    report = run(
        request,
        details=(first_details, second_details),
        targets=(first_target, second_target),
        assumptions=(record,),
    )

    mismatch = [issue for issue in report.issues if issue.relationship == ASSUMPTION_TARGET_MARKET]
    assert len(mismatch) == 1
    assert mismatch[0].source_entity_id == record.id
    assert mismatch[0].target_entity_id == second_target.id
    assert mismatch[0].explanation == (
        "The market assumption and its target market reference different market-expansion details."
    )


def test_duplicate_assumption_ids_are_reported_once() -> None:
    request = decision_request()
    details_record = details(request.id)
    duplicate_id = uuid4()
    records = (
        assumption(details_record.id, assumption_id=duplicate_id),
        assumption(details_record.id, assumption_id=duplicate_id),
    )
    report = run(request, details=(details_record,), targets=(target(details_record.id),), assumptions=records)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == DETAILS_ASSUMPTION
    assert issue.source_entity_type == "MarketExpansionDetails"
    assert issue.source_entity_id == details_record.id
    assert issue.target_entity_type == "MarketAssumption"
    assert issue.target_entity_id == duplicate_id
    assert issue.explanation == "Multiple supplied market assumptions use the same assumption ID."


# --- Target-market children ------------------------------------------------


@pytest.mark.parametrize(
    ("builder", "keyword", "relationship", "source_type", "label", "duplicate_label"),
    [
        (competitor, "competitors", TARGET_COMPETITOR, "CompetitorObservation", "competitor observation", "Multiple supplied competitor observations use the same observation ID."),
        (partnership, "partnerships", TARGET_PARTNERSHIP, "PartnershipInformation", "partnership information", "Multiple supplied partnership records use the same partnership ID."),
        (entry_cost, "costs", TARGET_ENTRY_COST, "EstimatedEntryCost", "estimated entry cost", "Multiple supplied estimated entry costs use the same cost ID."),
    ],
)
def test_target_market_child_unresolved_and_duplicate_references(
    builder, keyword, relationship, source_type, label, duplicate_label
) -> None:
    request = decision_request()
    details_record = details(request.id)
    valid_target = target(details_record.id)
    missing_target_id = uuid4()
    orphan = builder(missing_target_id)
    base = {"details": (details_record,), "targets": (valid_target,)}

    report = run(request, **base, **{keyword: (orphan,)})
    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == relationship
    assert issue.source_entity_type == source_type
    assert issue.source_entity_id == orphan.id
    assert issue.target_entity_type == "TargetMarket"
    assert issue.target_entity_id == missing_target_id
    assert issue.explanation == (
        f"The {label} references a target market absent from the supplied target-market collection."
    )

    duplicate_id = uuid4()
    first = builder(valid_target.id, **{_id_keyword(builder): duplicate_id})
    second = builder(valid_target.id, **{_id_keyword(builder): duplicate_id})
    duplicate_report = run(request, **base, **{keyword: (first, second)})
    assert len(duplicate_report.issues) == 1
    duplicate_issue = duplicate_report.issues[0]
    assert duplicate_issue.relationship == relationship
    assert duplicate_issue.source_entity_type == "TargetMarket"
    assert duplicate_issue.source_entity_id == valid_target.id
    assert duplicate_issue.target_entity_type == source_type
    assert duplicate_issue.target_entity_id == duplicate_id
    assert duplicate_issue.explanation == duplicate_label


def _id_keyword(builder) -> str:
    return {
        competitor: "competitor_id",
        partnership: "partnership_id",
        entry_cost: "cost_id",
    }[builder]


def test_multiple_unresolved_children_keep_input_order() -> None:
    request = decision_request()
    details_record = details(request.id)
    valid_target = target(details_record.id)
    first = competitor(uuid4())
    second = competitor(valid_target.id)
    third = competitor(uuid4())
    report = run(request, details=(details_record,), targets=(valid_target,), competitors=(first, second, third))
    assert [issue.source_entity_id for issue in report.issues] == [first.id, third.id]


def test_children_of_target_market_in_other_request_scope_resolve_without_extra_issue() -> None:
    request = decision_request()
    details_record = details(request.id)
    other_details = details(uuid4())
    other_target = target(other_details.id)
    child = competitor(other_target.id)
    report = run(
        request,
        details=(details_record, other_details),
        targets=(target(details_record.id), other_target),
        competitors=(child,),
    )
    assert all(issue.relationship != TARGET_COMPETITOR for issue in report.issues)


def test_duplicate_target_lookup_uses_first_occurrence_for_children() -> None:
    request = decision_request()
    details_record = details(request.id)
    duplicate_id = uuid4()
    report = run(
        request,
        details=(details_record,),
        targets=(target(details_record.id, target_id=duplicate_id), target(details_record.id, target_id=duplicate_id)),
        competitors=(competitor(duplicate_id),),
        partnerships=(partnership(duplicate_id),),
        costs=(entry_cost(duplicate_id),),
    )
    assert len(report.issues) == 1
    assert report.issues[0].relationship == DETAILS_TARGET_MARKET


# --- Evidence references ---------------------------------------------------


def test_evidence_references_unresolved_for_every_entity_type() -> None:
    request = decision_request()
    details_record = details(request.id)
    missing = {name: uuid4() for name in ("target", "assumption", "competitor", "partnership", "cost", "reference")}
    target_record = target(details_record.id, evidence_ids=(missing["target"],))
    assumption_record = assumption(details_record.id, evidence_ids=(missing["assumption"],))
    competitor_record = competitor(target_record.id, evidence_ids=(missing["competitor"],))
    partnership_record = partnership(target_record.id, evidence_ids=(missing["partnership"],))
    cost_record = entry_cost(
        target_record.id,
        evidence_ids=(missing["cost"],),
        calculated_from=(
            EntryCostReference(function_id="calculate-entry-cost"),
            EntryCostReference(evidence_id=missing["reference"]),
        ),
    )
    report = run(
        request,
        details=(details_record,),
        targets=(target_record,),
        assumptions=(assumption_record,),
        competitors=(competitor_record,),
        partnerships=(partnership_record,),
        costs=(cost_record,),
    )

    observed = [
        (issue.relationship, issue.source_entity_type, issue.source_entity_id, issue.target_entity_type, issue.target_entity_id)
        for issue in report.issues
    ]
    assert observed == [
        (TARGET_EVIDENCE, "TargetMarket", target_record.id, "EvidenceRecord", missing["target"]),
        (ASSUMPTION_EVIDENCE, "MarketAssumption", assumption_record.id, "EvidenceRecord", missing["assumption"]),
        (COMPETITOR_EVIDENCE, "CompetitorObservation", competitor_record.id, "EvidenceRecord", missing["competitor"]),
        (PARTNERSHIP_EVIDENCE, "PartnershipInformation", partnership_record.id, "EvidenceRecord", missing["partnership"]),
        (ENTRY_COST_EVIDENCE, "EstimatedEntryCost", cost_record.id, "EvidenceRecord", missing["cost"]),
        (ENTRY_COST_EVIDENCE, "EstimatedEntryCost", cost_record.id, "EvidenceRecord", missing["reference"]),
    ]
    assert report.issues[0].explanation == (
        "The target market references evidence absent from the supplied evidence collection."
    )
    assert report.issues[4].explanation == (
        "The estimated entry cost references evidence absent from the supplied evidence collection."
    )


def test_empty_evidence_reference_tuples_are_valid() -> None:
    request = decision_request()
    details_record = details(request.id)
    target_record = target(details_record.id, evidence_ids=())
    report = run(
        request,
        details=(details_record,),
        targets=(target_record,),
        competitors=(competitor(target_record.id, evidence_ids=()),),
    )
    assert report.is_valid is True


def test_evidence_from_other_request_is_not_restricted() -> None:
    request = decision_request()
    details_record = details(request.id)
    foreign_evidence = evidence(uuid4())
    target_record = target(details_record.id, evidence_ids=(foreign_evidence.id,))
    report = run(
        request,
        details=(details_record,),
        targets=(target_record,),
        evidence_records=(foreign_evidence,),
    )
    assert report.is_valid is True


def test_duplicate_evidence_ids_are_not_reported_here() -> None:
    request = decision_request()
    details_record = details(request.id)
    evidence_record = evidence(request.id)
    duplicate = evidence(request.id, evidence_id=evidence_record.id)
    report = run(
        request,
        details=(details_record,),
        targets=(target(details_record.id, evidence_ids=(evidence_record.id,)),),
        evidence_records=(evidence_record, duplicate),
    )
    assert report.is_valid is True


def test_each_unresolved_evidence_reference_is_reported_in_tuple_order() -> None:
    request = decision_request()
    details_record = details(request.id)
    first, second = uuid4(), uuid4()
    target_record = target(details_record.id, evidence_ids=(first, second))
    report = run(request, details=(details_record,), targets=(target_record,))
    assert [issue.target_entity_id for issue in report.issues] == [first, second]


# --- Combined behaviour ----------------------------------------------------


def test_multiple_independent_issues_have_deterministic_section_order() -> None:
    request = decision_request()
    details_record = details(request.id)
    other_details = details(uuid4())
    duplicate_target_id = uuid4()
    missing_evidence_id = uuid4()
    valid_target = target(details_record.id, target_id=duplicate_target_id, evidence_ids=(missing_evidence_id,))
    duplicate_target = target(details_record.id, target_id=duplicate_target_id)
    orphan_assumption = assumption(uuid4())
    orphan_competitor = competitor(uuid4())
    orphan_partnership = partnership(uuid4())
    orphan_cost = entry_cost(uuid4())

    kwargs = dict(
        details=(details_record, other_details),
        targets=(valid_target, duplicate_target),
        assumptions=(orphan_assumption,),
        competitors=(orphan_competitor,),
        partnerships=(orphan_partnership,),
        costs=(orphan_cost,),
    )
    report = run(request, **kwargs)
    repeated = run(request, **kwargs)

    assert report == repeated
    assert [issue.relationship for issue in report.issues] == [
        REQUEST_DETAILS,
        DETAILS_TARGET_MARKET,
        DETAILS_ASSUMPTION,
        TARGET_COMPETITOR,
        TARGET_PARTNERSHIP,
        TARGET_ENTRY_COST,
        TARGET_EVIDENCE,
    ]


def test_validator_does_not_mutate_inputs() -> None:
    graph = complete_graph()
    request = graph.pop("request")
    snapshots = {
        key: (value, tuple(item.model_dump() for item in value))
        for key, value in graph.items()
    }
    request_snapshot = request.model_dump()

    run(request, **graph)

    assert request.model_dump() == request_snapshot
    for key, (original, dumped) in snapshots.items():
        assert graph[key] is original
        assert tuple(item.model_dump() for item in graph[key]) == dumped

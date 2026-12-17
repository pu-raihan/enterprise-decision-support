from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.application.application_facade import ApplicationFacade
from backend.application.decision_request_service import (
    AggregateValidationFailure,
    DecisionRequestNotFoundError,
    DecisionRequestService,
    InMemoryDecisionRequestRepository,
)
from backend.application.evidence_ingestion_service import (
    DuplicateEvidenceConflictError,
    EvidenceIngestionService,
    InvalidEvidenceMetadataError,
    SourceRetrievalFailure,
)
from backend.application.validation_service import AggregateValidationService
from backend.domain.common import DataQualityAssessment, QualitativeLevel
from backend.domain.evidence import (
    EvidenceRecord,
    EvidenceType,
    GeneratedInterpretationProvenance,
    SyntheticGenerationProvenance,
    UserAssumptionProvenance,
)
from backend.orchestration.agents import EvidenceProcessingAgent, RiskAnalysisAgent
from backend.orchestration.analysis import (
    ContextInterpretation,
    EvidenceProcessingInput,
    RiskAnalysisInput,
)
from backend.orchestration.contracts import ExecutionContext
from backend.persistence.database import create_session_factory
from backend.persistence.models import Base
from backend.persistence.repository import SQLAlchemyDecisionRequestRepository
from backend.sources.contracts import (
    EvidenceSourceError,
    EvidenceSourceItem,
    EvidenceSourceMetadata,
    EvidenceSourceQuery,
    SourceAdapterContract,
    SourceItemErrorCode,
    UnknownEvidenceSourceError,
)
from backend.sources.local import LocalEvidenceSource
from backend.tests.application.test_m2_application_integration import aggregate
from backend.tests.orchestration.test_m32_analysis import evidence as m32_evidence


NOW = datetime(2026, 12, 17, 12, 30, 45, 987654, tzinfo=timezone.utc)


def metadata(*, source_type="internal_record", is_authorised=True, evidence_type="RetrievedFact",
             authorisation_reference="test-governance://authorized/fixture-1", created_by="fixture-source",
             source_owner="Synthetic Test Owner", synthetic_provenance=None,
             user_assumption_provenance=None, calculated_provenance=None,
             interpretation_provenance=None, observed_at_utc=NOW, confidence=QualitativeLevel.MEDIUM):
    return EvidenceSourceMetadata(
        source_type=source_type,
        source_name="Synthetic local test source",
        source_owner=source_owner,
        evidence_type=evidence_type,
        created_by=created_by,
        is_authorised=is_authorised,
        authorisation_reference=authorisation_reference,
        observed_at_utc=observed_at_utc,
        reporting_period_start=date(2026, 1, 1),
        reporting_period_end=date(2026, 12, 31),
        data_quality=DataQualityAssessment(assessment_basis="Explicit synthetic test metadata"),
        confidence=confidence,
        synthetic_provenance=synthetic_provenance,
        user_assumption_provenance=user_assumption_provenance,
        calculated_provenance=calculated_provenance,
        interpretation_provenance=interpretation_provenance,
    )


def adapter_for_items(source_id, items, *, source_type="internal_record"):
    class Adapter:
        contract = SourceAdapterContract(source_id=source_id, supported_source_types=(source_type,))

        def retrieve(self, request, query):
            return tuple(items)

    return Adapter()


def item(item_id=None, *, reference="record-1", payload=None, item_metadata=None):
    return EvidenceSourceItem(
        item_id=item_id or reference,
        source_reference=reference,
        payload=payload or {"decision_context": "investment planning", "amount": 125},
        metadata=item_metadata or metadata(),
    )


def local_source(root: Path, *, source_id="local-fixtures", source_metadata=None, max_size=4096):
    return LocalEvidenceSource(source_id, root, source_metadata or metadata(), max_file_size_bytes=max_size)


@pytest.mark.parametrize("extension,content,expected", [
    ("txt", "Plain fixture text", {"content": "Plain fixture text", "format": "text/plain"}),
    ("md", "# Fixture\n\nMarkdown stays data.", {"content": "# Fixture\n\nMarkdown stays data.", "format": "text/markdown"}),
    ("json", '{"category":"investment","count":2}', {"category": "investment", "count": 2}),
    ("csv", "name,value\nOption A,2\nOption B,3\n", {
        "columns": ["name", "value"], "rows": [{"name": "Option A", "value": "2"}, {"name": "Option B", "value": "3"}], "format": "text/csv"
    }),
])
def test_local_adapter_reads_supported_explicit_files_deterministically(tmp_path, extension, content, expected):
    (tmp_path / f"item.{extension}").write_bytes(content.encode("utf-8"))
    source = local_source(tmp_path)
    request = aggregate().request
    query = EvidenceSourceQuery(item_references=(f"item.{extension}",))
    first = source.retrieve(request, query)
    second = source.retrieve(request, query)
    assert first == second
    assert first[0].payload == expected
    assert first[0].source_reference == f"local://local-fixtures/item.{extension}"
    assert first[0].metadata.is_authorised is True


def test_local_adapter_sorts_explicit_items_and_does_not_scan(tmp_path):
    (tmp_path / "z.txt").write_text("z", encoding="utf-8")
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / "unselected.txt").write_text("ignored", encoding="utf-8")
    items = local_source(tmp_path).retrieve(aggregate().request, EvidenceSourceQuery(item_references=("z.txt", "a.txt")))
    assert [record.item_id for record in items] == ["a.txt", "z.txt"]


@pytest.mark.parametrize(("reference", "extension", "content", "limit", "error"), [
    ("data.exe", ".exe", "bad", 100, SourceItemErrorCode.UNSUPPORTED_FORMAT),
    ("bad.json", ".json", '{"unterminated":', 100, SourceItemErrorCode.MALFORMED_CONTENT),
    ("empty.json", ".json", "{}", 100, SourceItemErrorCode.MALFORMED_CONTENT),
    ("bad.json", ".json", '{"key":1,"key":2}', 100, SourceItemErrorCode.MALFORMED_CONTENT),
    ("bad.json", ".json", '{"x":NaN}', 100, SourceItemErrorCode.MALFORMED_CONTENT),
    ("bad.csv", ".csv", "a,b\n1\n", 100, SourceItemErrorCode.MALFORMED_CONTENT),
    ("bad.csv", ".csv", "a,a\n1,2\n", 100, SourceItemErrorCode.MALFORMED_CONTENT),
    ("bad.txt", ".txt", b"\xff", 100, SourceItemErrorCode.INVALID_ENCODING),
    ("large.txt", ".txt", "123456", 3, SourceItemErrorCode.SIZE_LIMIT),
    ("empty.md", ".md", "", 100, SourceItemErrorCode.EMPTY_CONTENT),
])
def test_local_adapter_rejects_malformed_or_unsupported_items(tmp_path, reference, extension, content, limit, error):
    path = tmp_path / reference
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    with pytest.raises(EvidenceSourceError) as caught:
        local_source(tmp_path, max_size=limit).retrieve(aggregate().request, EvidenceSourceQuery(item_references=(reference,)))
    assert caught.value.code == error
    assert reference in str(caught.value)
    assert "unterminated" not in str(caught.value) and "123456" not in str(caught.value)


@pytest.mark.parametrize("reference", ["../outside.txt", "nested/../../outside.txt", "C:\\outside.txt", "..\\outside.txt", "/etc/passwd"])
def test_local_adapter_rejects_traversal_and_absolute_locations(tmp_path, reference):
    with pytest.raises(EvidenceSourceError) as caught:
        local_source(tmp_path).retrieve(aggregate().request, EvidenceSourceQuery(item_references=(reference,)))
    assert caught.value.code == SourceItemErrorCode.PATH_NOT_PERMITTED


def test_local_adapter_rejects_outside_and_missing_items(tmp_path):
    outside = tmp_path.parent / f"{tmp_path.name}-outside.txt"
    outside.write_text("outside", encoding="utf-8")
    (tmp_path / "nested").mkdir()
    with pytest.raises(EvidenceSourceError) as missing:
        local_source(tmp_path).retrieve(aggregate().request, EvidenceSourceQuery(item_references=("missing.txt",)))
    assert missing.value.code == SourceItemErrorCode.MISSING_ITEM
    with pytest.raises(EvidenceSourceError) as traversal:
        local_source(tmp_path).retrieve(aggregate().request, EvidenceSourceQuery(item_references=(f"../{outside.name}",)))
    assert traversal.value.code == SourceItemErrorCode.PATH_NOT_PERMITTED


def test_local_adapter_rejects_symlink_escape_when_supported(tmp_path):
    outside = tmp_path.parent / f"{tmp_path.name}-outside.md"
    outside.write_text("outside", encoding="utf-8")
    link = tmp_path / "link.md"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is unavailable in this Windows environment")
    with pytest.raises(EvidenceSourceError) as caught:
        local_source(tmp_path).retrieve(aggregate().request, EvidenceSourceQuery(item_references=("link.md",)))
    assert caught.value.code == SourceItemErrorCode.PATH_NOT_PERMITTED


def sqlite_facade(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'evidence.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    validation = AggregateValidationService()
    repository = SQLAlchemyDecisionRequestRepository(create_session_factory(engine), validation)
    service = DecisionRequestService(repository=repository, validation_service=validation)
    return ApplicationFacade(decision_request_service=service, validation_service=validation), engine


@pytest.mark.parametrize("repository_kind", ["memory", "sqlite"])
def test_successful_ingestion_mapping_hash_and_retrieval(repository_kind, tmp_path):
    if repository_kind == "memory":
        facade = ApplicationFacade()
        engine = None
    else:
        facade, engine = sqlite_facade(tmp_path)
    try:
        initial = aggregate()
        facade.create_request(initial)
        content = item(item_metadata=metadata(authorisation_reference="test-governance://ref-abc", created_by="SyntheticFeed"))
        service = EvidenceIngestionService(facade, (adapter_for_items("feed", (content,)),), clock=lambda: NOW)
        result = service.ingest(initial.request.id, "feed", EvidenceSourceQuery(item_references=("record-1",)))
        assert len(result.ingested_records) == 1 and not result.duplicate_records
        record = result.ingested_records[0]
        stored = facade.get_request(initial.request.id).evidence_records[0]
        assert record == stored and stored.decision_request_id == initial.request.id
        assert stored.source_type == "internal_record" and stored.source_name == "Synthetic local test source"
        assert stored.source_owner == "Synthetic Test Owner" and stored.created_by == "SyntheticFeed"
        assert stored.authorisation_reference == "test-governance://ref-abc" and stored.is_authorised
        assert stored.retrieved_at_utc == NOW == stored.created_at_utc
        assert stored.content_hash != "0" * 64 and len(stored.content_hash) == 64
    finally:
        if engine is not None:
            engine.dispose()


def test_ingested_evidence_survives_sql_repository_reopen(tmp_path):
    facade, engine = sqlite_facade(tmp_path)
    initial = aggregate()
    facade.create_request(initial)
    supplied = item(payload={"topic": "retained test payload", "value": 17})
    result = EvidenceIngestionService(facade, (adapter_for_items("feed", (supplied,)),), clock=lambda: NOW).ingest(
        initial.request.id, "feed", EvidenceSourceQuery(item_references=("record-1",)))
    engine.dispose()

    reopened = create_engine(f"sqlite:///{(tmp_path / 'evidence.sqlite').as_posix()}")
    try:
        validation = AggregateValidationService()
        repository = SQLAlchemyDecisionRequestRepository(create_session_factory(reopened), validation)
        restored = repository.get(initial.request.id)
        assert restored is not None
        assert restored.evidence_records == result.ingested_records
        assert restored.evidence_records[0].payload == supplied.payload
        assert restored.evidence_records[0].content_hash == result.ingested_records[0].content_hash
    finally:
        reopened.dispose()


def test_repeated_ingestion_returns_duplicate_without_replacement(tmp_path):
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)
    content = item()
    service = EvidenceIngestionService(facade, (adapter_for_items("feed", (content,)),), clock=lambda: NOW)
    first = service.ingest(initial.request.id, "feed", EvidenceSourceQuery(item_references=("record-1",)))
    changed_clock = EvidenceIngestionService(facade, (adapter_for_items("feed", (content,)),),
                                             clock=lambda: datetime(2026, 12, 18, tzinfo=timezone.utc))
    second = changed_clock.ingest(initial.request.id, "feed", EvidenceSourceQuery(item_references=("record-1",)))
    assert second.ingested_records == () and second.duplicate_records == first.ingested_records
    assert facade.get_request(initial.request.id).evidence_records == first.ingested_records


def test_adapter_cannot_return_items_outside_explicit_query():
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)
    source = adapter_for_items("feed", (item(item_id="not-requested"),))
    before = facade.get_request(initial.request.id)
    with pytest.raises(SourceRetrievalFailure):
        EvidenceIngestionService(facade, (source,), clock=lambda: NOW).ingest(
            initial.request.id, "feed", EvidenceSourceQuery(item_references=("requested",)))
    assert facade.get_request(initial.request.id) == before


def test_conflicting_repeat_is_rejected_without_overwrite(tmp_path):
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)
    first_item = item(payload={"text": "original"})
    first = EvidenceIngestionService(facade, (adapter_for_items("feed", (first_item,)),), clock=lambda: NOW)
    first.ingest(initial.request.id, "feed", EvidenceSourceQuery(item_references=("record-1",)))
    modified = item(payload={"text": "modified"})
    second = EvidenceIngestionService(facade, (adapter_for_items("feed", (modified,)),), clock=lambda: NOW)
    before = facade.get_request(initial.request.id)
    with pytest.raises(DuplicateEvidenceConflictError):
        second.ingest(initial.request.id, "feed", EvidenceSourceQuery(item_references=("record-1",)))
    assert facade.get_request(initial.request.id) == before


def test_synthetic_provenance_and_unauthorised_records_are_preserved():
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)
    reference = "fixture://synthetic/dataset-v1"
    source_metadata = metadata(
        source_type="synthetic_dataset", is_authorised=False, evidence_type=EvidenceType.SYNTHETIC_DATA,
        authorisation_reference=None, created_by="SyntheticGenerator",
        synthetic_provenance=SyntheticGenerationProvenance(
            generator="FixtureBuilder", dataset_reference=reference, dataset_version="v1", generated_at_utc=NOW,
        ),
    )
    supplied = item(item_id="synthetic-1", reference=reference, item_metadata=source_metadata)
    result = EvidenceIngestionService(facade, (adapter_for_items("synthetic", (supplied,), source_type="synthetic_dataset"),),
                                      clock=lambda: NOW).ingest(initial.request.id, "synthetic", EvidenceSourceQuery(item_references=("synthetic-1",)))
    record = result.ingested_records[0]
    assert record.evidence_type == EvidenceType.SYNTHETIC_DATA and not record.is_authorised
    assert record.authorisation_reference is None and record.synthetic_provenance == source_metadata.synthetic_provenance


@pytest.mark.parametrize("provenance_kind", ["calculated", "interpretation"])
def test_existing_calculated_and_generated_provenance_are_preserved(provenance_kind):
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)
    if provenance_kind == "calculated":
        source_type, evidence_type = "deterministic_function", EvidenceType.CALCULATED_VALUE
        provenance = {"calculated_provenance": {
            "function_id": "calculate-entry-cost", "tool_id": None,
            "input_evidence_ids": (uuid4(),),
        }}
    else:
        source_type, evidence_type = "agent_generated", EvidenceType.GENERATED_INTERPRETATION
        provenance = {"interpretation_provenance": {
            "agent_role": "TestInterpreter", "workflow_execution_id": uuid4(), "agent_execution_id": uuid4(),
        }}
    values = metadata(source_type=source_type, is_authorised=False, evidence_type=evidence_type,
                      authorisation_reference=None).model_dump()
    values.update(provenance)
    source_metadata = EvidenceSourceMetadata.model_validate(values)
    supplied = item(item_id=provenance_kind, reference=f"fixture://{provenance_kind}", item_metadata=source_metadata)
    result = EvidenceIngestionService(facade, (adapter_for_items(provenance_kind, (supplied,), source_type=source_type),),
                                      clock=lambda: NOW).ingest(
        initial.request.id, provenance_kind, EvidenceSourceQuery(item_references=(provenance_kind,)))
    record = result.ingested_records[0]
    assert getattr(record, f"{provenance_kind}_provenance") == getattr(source_metadata, f"{provenance_kind}_provenance")


def test_missing_authorisation_is_not_interpreted_as_approval():
    unapproved_fact_metadata = metadata(is_authorised=False, authorisation_reference=None)
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)
    with pytest.raises(InvalidEvidenceMetadataError):
        EvidenceIngestionService(facade, (adapter_for_items("untrusted", (item(item_metadata=unapproved_fact_metadata),)),),
                                 clock=lambda: NOW).ingest(
            initial.request.id, "untrusted", EvidenceSourceQuery(item_references=("record-1",)))
    assert facade.get_request(initial.request.id) == initial
    # The source supplies an explicit UserAssumption classification, not a RetrievedFact.
    source_metadata = metadata(source_type="user_submission", is_authorised=False, evidence_type="UserAssumption",
                               authorisation_reference=None, created_by="Reviewer",
                               user_assumption_provenance=UserAssumptionProvenance(
                                   attributed_to="Reviewer", attribution_basis="Explicit test submission"))
    supplied = item(item_metadata=source_metadata)
    result = EvidenceIngestionService(facade, (adapter_for_items("user", (supplied,), source_type="user_submission"),),
                                      clock=lambda: NOW).ingest(initial.request.id, "user", EvidenceSourceQuery(item_references=("record-1",)))
    assert result.ingested_records[0].evidence_type == EvidenceType.USER_ASSUMPTION
    assert not result.ingested_records[0].is_authorised and result.ingested_records[0].authorisation_reference is None


@pytest.mark.parametrize("changes", [
    {"source_type": "not-registered"},
    {"evidence_type": "RetrievedFact", "source_type": "synthetic_dataset", "is_authorised": False,
     "authorisation_reference": None, "synthetic_provenance": None},
    {"evidence_type": "CalculatedValue", "source_type": "internal_record"},
    {"evidence_type": "GeneratedInterpretation", "source_type": "internal_record"},
])
def test_invalid_metadata_is_rejected_before_any_write(changes):
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)
    values = metadata().model_dump()
    values.update(changes)
    invalid = (metadata().model_copy(update=changes) if changes.get("source_type") == "not-registered"
               else EvidenceSourceMetadata.model_validate(values))
    supplied = item(item_metadata=invalid)
    service = EvidenceIngestionService(facade, (adapter_for_items("feed", (supplied,)),), clock=lambda: NOW)
    before = facade.get_request(initial.request.id)
    with pytest.raises(InvalidEvidenceMetadataError):
        service.ingest(initial.request.id, "feed", EvidenceSourceQuery(item_references=("record-1",)))
    assert facade.get_request(initial.request.id) == before


def test_missing_request_unknown_adapter_and_source_failure():
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)
    source = adapter_for_items("known", ())
    service = EvidenceIngestionService(facade, (source,))
    with pytest.raises(DecisionRequestNotFoundError):
        service.ingest(uuid4(), "known", EvidenceSourceQuery())
    with pytest.raises(UnknownEvidenceSourceError):
        service.ingest(initial.request.id, "absent", EvidenceSourceQuery())

    class BrokenAdapter:
        contract = SourceAdapterContract(source_id="broken", supported_source_types=("internal_record",))

        def retrieve(self, request, query):
            raise RuntimeError("sensitive source content must not leak")

    with pytest.raises(SourceRetrievalFailure) as failure:
        EvidenceIngestionService(facade, (BrokenAdapter(),)).ingest(initial.request.id, "broken", EvidenceSourceQuery())
    assert "sensitive source content" not in str(failure.value)


def test_source_error_and_metadata_claim_cannot_be_forged_by_registry_presence():
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)

    class NotAuthorisedAdapter:
        contract = SourceAdapterContract(source_id="untrusted", supported_source_types=("internal_record",))

        def retrieve(self, request, query):
            return (item(item_metadata=metadata(is_authorised=False, evidence_type="UserAssumption",
                source_type="user_submission", authorisation_reference=None, created_by="reviewer")),)

    with pytest.raises(InvalidEvidenceMetadataError):
        EvidenceIngestionService(facade, (NotAuthorisedAdapter(),)).ingest(
            initial.request.id, "untrusted", EvidenceSourceQuery(item_references=("record-1",)))
    assert facade.get_request(initial.request.id) == initial


def test_aggregate_validation_and_persistence_failures_leave_evidence_unchanged(monkeypatch):
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)
    source = adapter_for_items("feed", (item(),))
    service = EvidenceIngestionService(facade, (source,), clock=lambda: NOW)
    before = facade.get_request(initial.request.id)
    original_replace = facade.decision_requests.replace_aggregate

    def validation_failure(request_id, updated):
        from backend.integration.validation import IntegrationValidationIssue, IntegrationValidationReport
        raise AggregateValidationFailure(IntegrationValidationReport(issues=(IntegrationValidationIssue(
            relationship="test", source_entity_type="DecisionRequest", source_entity_id=request_id,
            target_entity_type="EvidenceRecord", target_entity_id=uuid4(), explanation="forced failure"),)))

    monkeypatch.setattr(facade.decision_requests, "replace_aggregate", validation_failure)
    with pytest.raises(AggregateValidationFailure):
        service.ingest(initial.request.id, "feed", EvidenceSourceQuery(item_references=("record-1",)))
    monkeypatch.setattr(facade.decision_requests, "replace_aggregate", original_replace)
    assert facade.get_request(initial.request.id) == before

    def persistence_failure(request_id, updated):
        raise OSError("database unavailable")

    monkeypatch.setattr(facade.decision_requests, "replace_aggregate", persistence_failure)
    with pytest.raises(OSError, match="database unavailable"):
        service.ingest(initial.request.id, "feed", EvidenceSourceQuery(item_references=("record-1",)))
    assert facade.get_request(initial.request.id) == before


def test_ingested_evidence_is_consumed_by_existing_m32_evidence_and_risk_agents():
    facade = ApplicationFacade()
    initial = aggregate()
    ev_source = m32_evidence(initial.request.id)
    # Reuse the existing M3.2 evidence fixture's provenance schema through the adapter contract.
    source_metadata = EvidenceSourceMetadata(
        source_type=ev_source.source_type,
        source_name=ev_source.source_name,
        source_owner=ev_source.source_owner,
        evidence_type=ev_source.evidence_type,
        created_by=ev_source.created_by,
        is_authorised=ev_source.is_authorised,
        authorisation_reference=ev_source.authorisation_reference,
        observed_at_utc=ev_source.observed_at_utc,
        reporting_period_start=ev_source.reporting_period_start,
        reporting_period_end=ev_source.reporting_period_end,
        data_quality=ev_source.data_quality,
        confidence=ev_source.confidence,
        sensitivity=ev_source.sensitivity,
    )
    source_item = item(item_id="fixture", reference="ERP/INGESTED/2026-Q4", payload=ev_source.payload, item_metadata=source_metadata)
    facade.create_request(initial)
    ingested = EvidenceIngestionService(facade, (adapter_for_items("erp-fixture", (source_item,), source_type=ev_source.source_type),),
                                        clock=lambda: NOW).ingest(initial.request.id, "erp-fixture", EvidenceSourceQuery(item_references=("fixture",)))
    context_model = initial.contexts[0]
    interpretation = ContextInterpretation(objective_summary=context_model.objective,
        context_reference_ids=(context_model.id,), key_constraints=tuple(context_model.constraints))
    evidence_agent = EvidenceProcessingAgent()
    execution = ExecutionContext(decision_request_id=initial.request.id, workflow_execution_id=uuid4(),
        agent_execution_id=uuid4(), agent_id=evidence_agent.contract.agent_id, agent_role=evidence_agent.contract.role,
        allowed_capabilities=evidence_agent.contract.permitted_capabilities,
        task_scope="Assess supplied evidence provenance and relevance")
    assessed = evidence_agent.assess(execution, EvidenceProcessingInput(
        request=initial.request, evidence_records=ingested.ingested_records, context_interpretation=interpretation))
    assert assessed.assessments[0].evidence_id == ingested.ingested_records[0].id
    assert assessed.assessments[0].explicitly_authorised and assessed.assessments[0].integrity.value == "NotCheckable"

    risk_agent = RiskAnalysisAgent()
    risk_context = ExecutionContext(decision_request_id=initial.request.id, workflow_execution_id=execution.workflow_execution_id,
        agent_execution_id=uuid4(), agent_id=risk_agent.contract.agent_id, agent_role=risk_agent.contract.role,
        allowed_capabilities=risk_agent.contract.permitted_capabilities,
        task_scope="Identify and assess risks using context, evidence assessments and assumptions")
    risk_result = risk_agent.assess(risk_context, RiskAnalysisInput(
        request=initial.request, context_interpretation=interpretation, evidence_assessment=assessed,
        assessment_timestamp_utc=NOW))
    assert risk_result.risk_records == ()

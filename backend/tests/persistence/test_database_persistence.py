"""SQLite-backed persistence contract tests; no external database is needed."""

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import event, inspect, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.schema import CreateTable

from backend.application.application_facade import ApplicationFacade
from backend.application.approval_service import DuplicateApprovalError
from backend.application.decision_request_service import (
    AggregateValidationFailure,
    DecisionRequestNotFoundError,
    DecisionRequestService,
    DuplicateDecisionRequestError,
    InMemoryDecisionRequestRepository,
)
from backend.application.validation_service import AggregateValidationService, DecisionRequestAggregateInput
from backend.calculations.mcda_engine import DeterministicMCDAEngine, InMemoryApprovedMCDAResolver
from backend.domain.common import DataQualityAssessment, DataQualityDimension, DecisionStatus
from backend.orchestration.m35_graph import IntegratedDecisionWorkflow
from backend.persistence.codec import SCHEMA_VERSION, SnapshotFormatError, decode_snapshot, encode_snapshot
from backend.persistence.database import (
    DatabaseConfigurationError,
    _normalize_database_url,
    create_database_engine,
    create_session_factory,
    database_url_from_env,
    session_scope,
    validate_database_connection,
)
from backend.persistence.models import Base, DecisionRequestAggregate
from backend.persistence.repository import SQLAlchemyDecisionRequestRepository, _is_duplicate_primary_key
from backend.tests.application.test_m2_application_integration import aggregate, approval, final_decision
from backend.tests.orchestration.test_m32_analysis import evidence
from backend.tests.orchestration.test_m35_graph import (
    build_case, respond, review_approval, to_recommendation,
)


ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def db_url(tmp_path):
    return f"sqlite:///{(tmp_path / 'isolated.sqlite').as_posix()}"


@pytest.fixture
def alembic_config(db_url):
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", db_url.replace("%", "%%"))
    return config


@pytest.fixture
def engine(alembic_config, db_url):
    command.upgrade(alembic_config, "head")
    engine = create_database_engine(db_url)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def factory(engine):
    return create_session_factory(engine)


@pytest.fixture
def repository(factory):
    return SQLAlchemyDecisionRequestRepository(factory)


@pytest.fixture
def sql_facade(repository):
    validation = AggregateValidationService()
    service = DecisionRequestService(repository=repository, validation_service=validation)
    return ApplicationFacade(decision_request_service=service, validation_service=validation)


@pytest.mark.parametrize("value", [None, "", "  \t"])
def test_missing_environment_url(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("DATABASE_URL", value)
    with pytest.raises(DatabaseConfigurationError, match="DATABASE_URL is required"):
        database_url_from_env()
    with pytest.raises(DatabaseConfigurationError):
        create_database_engine()


def test_url_configuration_normalization_and_no_secret_leak(monkeypatch, db_url):
    secret = "sensitive-password-xyz"
    url = f"postgresql://user:{secret}@localhost/db"
    monkeypatch.setenv("DATABASE_URL", f"  {url}  ")
    assert database_url_from_env() == url.replace("postgresql://", "postgresql+psycopg://")
    assert _normalize_database_url("postgresql+psycopg://host/db") == "postgresql+psycopg://host/db"
    with pytest.raises(DatabaseConfigurationError) as error:
        _normalize_database_url("")
    assert secret not in str(error.value)
    # Explicit URLs take precedence and engine construction does not connect.
    engine = create_database_engine(db_url)
    try:
        assert engine.hide_parameters
        assert inspect(engine).get_table_names() == []
        validate_database_connection(engine)
    finally:
        engine.dispose()


def test_connection_and_session_lifecycle_on_failure(engine, factory):
    checkouts, checkins = [], []
    event.listen(engine, "checkout", lambda *args: checkouts.append(1))
    event.listen(engine, "checkin", lambda *args: checkins.append(1))
    validate_database_connection(engine)
    assert len(checkouts) == len(checkins) == 1
    with pytest.raises(RuntimeError, match="abort"):
        with session_scope(factory) as session:
            session.add(DecisionRequestAggregate(request_id=uuid4(), schema_version=1, payload="transient"))
            session.flush()
            raise RuntimeError("abort")
    assert len(checkouts) == len(checkins)
    with session_scope(factory) as session:
        assert session.query(DecisionRequestAggregate).count() == 0
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE decision_request_aggregates"))
    with pytest.raises(OperationalError):
        SQLAlchemyDecisionRequestRepository(factory).contains(uuid4())
    assert len(checkouts) == len(checkins)


def test_connection_validation_failure_returns_connection(engine):
    checkouts, checkins = [], []
    event.listen(engine, "checkout", lambda *args: checkouts.append(1))
    event.listen(engine, "checkin", lambda *args: checkins.append(1))

    def fail_query(*args):
        raise RuntimeError("simulated connection failure")

    event.listen(engine, "before_cursor_execute", fail_query)
    try:
        with pytest.raises(RuntimeError, match="simulated connection failure"):
            validate_database_connection(engine)
    finally:
        event.remove(engine, "before_cursor_execute", fail_query)
    assert len(checkouts) == len(checkins) == 1
    validate_database_connection(engine)


def test_database_errors_hide_sensitive_parameters(factory):
    secret = "secret-in-sql-parameters"
    with pytest.raises(IntegrityError) as error:
        with session_scope(factory) as session:
            session.add(DecisionRequestAggregate(request_id=uuid4(), schema_version=0, payload=secret))
    assert secret not in str(error.value)
    assert "parameters hidden" in str(error.value)


def test_alembic_upgrade_downgrade_reupgrade_and_metadata(alembic_config, db_url):
    command.upgrade(alembic_config, "head")
    engine = create_database_engine(db_url)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0001_decision_aggregates"
            assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
        inspector = inspect(engine)
        assert inspector.get_pk_constraint("decision_request_aggregates")["constrained_columns"] == ["request_id"]
        assert {c["name"] for c in inspector.get_check_constraints("decision_request_aggregates")} == {
            "ck_decision_request_aggregates_schema_version_positive"
        }
        command.downgrade(alembic_config, "base")
        assert "decision_request_aggregates" not in inspect(engine).get_table_names()
        command.upgrade(alembic_config, "head")
        with engine.connect() as connection:
            assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0001_decision_aggregates"
    finally:
        engine.dispose()


def test_migration_url_environment_fallback_and_explicit_precedence(tmp_path, monkeypatch):
    env_url = f"sqlite:///{(tmp_path / 'environment.sqlite').as_posix()}"
    explicit_url = f"sqlite:///{(tmp_path / 'explicit%name.sqlite').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", env_url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", explicit_url.replace("%", "%%"))
    command.upgrade(config, "head")
    assert (tmp_path / "explicit%name.sqlite").exists()
    assert not (tmp_path / "environment.sqlite").exists()
    config.remove_main_option("sqlalchemy.url")
    command.upgrade(config, "head")
    assert (tmp_path / "environment.sqlite").exists()
    monkeypatch.delenv("DATABASE_URL")
    with pytest.raises(DatabaseConfigurationError, match="DATABASE_URL is required"):
        command.upgrade(config, "head")


def test_metadata_comparison_detects_schema_drift(engine):
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE decision_request_aggregates ADD COLUMN unexpected TEXT"))
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    assert any(diff[0] == "remove_column" and diff[2] == "decision_request_aggregates" for diff in differences)


def test_postgresql_ddl_compiles_without_connection():
    ddl = str(CreateTable(DecisionRequestAggregate.__table__).compile(dialect=postgresql.dialect()))
    assert "request_id UUID NOT NULL" in ddl
    assert "schema_version INTEGER NOT NULL" in ddl
    assert "payload TEXT NOT NULL" in ddl
    assert "PRIMARY KEY (request_id)" in ddl
    assert "CHECK (schema_version > 0)" in ddl


@pytest.mark.parametrize("kind", ["memory", "sqlite"])
def test_repository_shared_contract(kind, repository):
    repo = repository if kind == "sqlite" else InMemoryDecisionRequestRepository()
    item = aggregate()
    missing = uuid4()
    assert not repo.contains(missing) and repo.get(missing) is None
    assert repo.add(item) == item and repo.contains(item.request.id)
    with pytest.raises(DuplicateDecisionRequestError):
        repo.add(item)
    copy = repo.get(item.request.id)
    copy.contexts[0].objective = "Local mutation"
    assert repo.get(item.request.id) == item
    changed = item.model_copy(deep=True)
    changed.contexts[0].objective = "Replacement objective"
    assert repo.replace(changed) == changed
    assert repo.get(item.request.id) == changed
    upsert = aggregate()
    assert repo.replace(upsert) == upsert and repo.get(upsert.request.id) == upsert


def test_repository_survives_engine_disposal_and_reopen(engine, repository, db_url):
    item = aggregate()
    repository.add(item)
    engine.dispose()
    reopened = create_database_engine(db_url)
    try:
        assert SQLAlchemyDecisionRequestRepository(create_session_factory(reopened)).get(item.request.id) == item
    finally:
        reopened.dispose()


def test_failed_constraints_roll_back_and_non_primary_uniqueness_propagates(engine, factory, repository):
    first = aggregate()
    repository.add(first)
    with pytest.raises(IntegrityError):
        with session_scope(factory) as session:
            session.add(DecisionRequestAggregate(request_id=uuid4(), schema_version=0, payload="invalid"))
    with session_scope(factory) as session:
        assert session.query(DecisionRequestAggregate).count() == 1
    with engine.begin() as connection:
        connection.execute(text("CREATE UNIQUE INDEX unique_schema_for_test ON decision_request_aggregates (schema_version)"))
    second = aggregate()
    with pytest.raises(IntegrityError) as error:
        repository.add(second)
    assert not _is_duplicate_primary_key(error.value)
    assert repository.get(first.request.id) == first and not repository.contains(second.request.id)


@pytest.mark.parametrize("code,constraint,table,expected", [
    ("23505", "decision_request_aggregates_pkey", "decision_request_aggregates", True),
    ("23505", "decision_request_aggregates_pkey", None, True),
    ("23505", "other", "decision_request_aggregates", False),
    ("23505", "decision_request_aggregates_pkey", "other", False),
    ("23503", "decision_request_aggregates_pkey", "decision_request_aggregates", False),
])
def test_postgres_duplicate_diagnostics(code, constraint, table, expected):
    original = Exception("simulated")
    original.sqlstate = code
    original.diag = SimpleNamespace(constraint_name=constraint, table_name=table)
    assert _is_duplicate_primary_key(IntegrityError("insert", {}, original)) is expected


def test_facade_injected_validation_and_services(sql_facade):
    item = aggregate()
    assert sql_facade.decision_requests.validation_service is sql_facade.validation_service
    assert sql_facade.create_request(item) == item
    with pytest.raises(DuplicateDecisionRequestError):
        sql_facade.create_request(item)
    with pytest.raises(DecisionRequestNotFoundError):
        sql_facade.get_request(uuid4())
    workflow = sql_facade.start_workflow(item.request.id)
    record = approval(item.request.id, workflow_id=workflow.id)
    assert sql_facade.record_approval(item.request.id, record) == record
    with pytest.raises(DuplicateApprovalError):
        sql_facade.record_approval(item.request.id, record)
    decision = final_decision(item.request.id, record.id, alternative_id=item.alternatives[0].id)
    assert sql_facade.record_final_decision(item.request.id, decision) == decision
    current, report = sql_facade.get_current_aggregate(item.request.id)
    assert report.is_valid and current.workflows == (workflow,)
    assert current.approvals == (record,) and current.final_decisions == (decision,)


def complete_workflow(facade, data):
    workflow = IntegratedDecisionWorkflow(facade)
    state, mcda_approval, revision, snapshot, supplied = to_recommendation(workflow, facade, data, revision=True)
    final_approval = review_approval(data, supplied.recommendation_id)
    state = respond(workflow, data, state, "recommendation", approval=final_approval)
    decision = final_decision(data.request_id, final_approval.id, recommendation_id=supplied.recommendation_id,
                              alternative_id=data.candidates[0].id)
    state = respond(workflow, data, state, "final_decision", final_decision=decision)
    assert state.values["status"] == "completed" and not state.next
    return facade.get_request(data.request_id), (mcda_approval, revision, snapshot, final_approval, decision)


def test_full_aggregate_roundtrip_and_migrate_from_memory(sql_facade, engine, db_url):
    memory, data = build_case(scores=("80.12345678901234567890000", "40"))
    initial = memory.get_request(data.request_id)
    initial.evidence_records[0].payload = {"mixed": [None, True, 12, 1.25, "x", {"nested": [False, 0]}]}
    initial.evidence_records[0].data_quality = DataQualityAssessment(
        assessed_dimensions=frozenset({DataQualityDimension.COMPLETENESS, DataQualityDimension.FRESHNESS}),
        assessment_basis="Explicitly assessed",
    )
    memory.decision_requests.replace_aggregate(data.request_id, initial)
    complete, (mcda_approval, revision, snapshot, final_approval, decision) = complete_workflow(memory, data)
    # Add independently valid synthetic evidence to exercise typed provenance.
    synthetic = evidence(data.request_id, authorised=False, source_reference="synthetic/test")
    complete = DecisionRequestAggregateInput.model_validate({**complete.model_dump(),
        "evidence_records": (*complete.evidence_records, synthetic)})
    memory.decision_requests.replace_aggregate(data.request_id, complete)
    complete = memory.get_request(data.request_id)
    assert sql_facade.create_request(complete) == complete
    engine.dispose()
    reopened = create_database_engine(db_url)
    try:
        repo = SQLAlchemyDecisionRequestRepository(create_session_factory(reopened))
        restored = repo.get(data.request_id)
        assert restored == complete
        assert restored.model_dump(mode="python") == complete.model_dump(mode="python")
        assert isinstance(restored.request.id, UUID)
        assert isinstance(restored.request.created_at_utc, datetime)
        assert restored.request.created_at_utc.tzinfo == timezone.utc
        assert isinstance(restored.request.status, DecisionStatus)
        quality = restored.evidence_records[0].data_quality.assessed_dimensions
        assert quality == frozenset({DataQualityDimension.COMPLETENESS, DataQualityDimension.FRESHNESS})
        assert all(isinstance(d, DataQualityDimension) for d in quality)
        assert restored.evidence_records[0].payload == initial.evidence_records[0].payload
        assert restored.evidence_records[1].synthetic_provenance == synthetic.synthetic_provenance
        assert restored.alternatives[-1].source_execution_id is not None
        score = restored.mcda_proposals[0].alternative_scores[0].proposed_score
        assert isinstance(score, Decimal) and str(score) == "80.12345678901234567890000"
        assert restored.mcda_revisions == (revision,) and restored.approved_mcdas == (snapshot,)
        assert restored.approvals == (mcda_approval, final_approval)
        assert restored.recommendations and restored.final_decisions == (decision,)
        result = restored.mcda_results[0]
        calculator = DeterministicMCDAEngine(InMemoryApprovedMCDAResolver({snapshot.id: snapshot}),
            id_factory=lambda: result.id, timestamp_factory=lambda: result.calculation_timestamp_utc)
        assert calculator.calculate(snapshot.id) == result
    finally:
        reopened.dispose()


def test_integrated_workflow_runs_on_sql_facade(sql_facade):
    memory, data = build_case()
    sql_facade.create_request(memory.get_request(data.request_id))
    result, (_, revision, snapshot, _, decision) = complete_workflow(sql_facade, data)
    assert result.mcda_revisions == (revision,) and result.approved_mcdas == (snapshot,)
    assert result.mcda_results and result.recommendations and result.final_decisions == (decision,)


@pytest.mark.parametrize("operation", ["add", "replace"])
def test_invalid_aggregates_do_not_write(repository, operation):
    valid = aggregate()
    repository.add(valid)
    invalid = valid.model_copy(deep=True)
    invalid.contexts[0].decision_request_id = uuid4()
    with pytest.raises(AggregateValidationFailure):
        getattr(repository, operation)(invalid)
    assert repository.get(valid.request.id) == valid
    invalid = valid.model_copy(deep=True)
    invalid.request.title = 123
    with pytest.raises(ValueError, match="strict model validation"):
        getattr(repository, operation)(invalid)
    assert repository.get(valid.request.id) == valid


def test_invalid_new_aggregate_is_not_inserted(repository):
    invalid = aggregate()
    invalid.contexts[0].decision_request_id = uuid4()
    with pytest.raises(AggregateValidationFailure):
        repository.add(invalid)
    assert not repository.contains(invalid.request.id)


@pytest.mark.parametrize("corruption", [
    "invalid_json", "duplicate_keys", "unsupported_document_version", "bool_document_version",
    "unknown_tag", "extra_tag_field", "missing_field", "unknown_model_field", "id_mismatch", "column_version",
])
def test_corrupt_snapshots_are_rejected_without_payload_leak(factory, repository, corruption):
    secret = "sensitive-payload-marker"
    item = aggregate()
    item.request.title = secret
    repository.add(item)
    document = json.loads(encode_snapshot(item))
    payload = None
    column_version = SCHEMA_VERSION
    if corruption == "invalid_json":
        payload = '{"secret":"' + secret
    elif corruption == "duplicate_keys":
        payload = '{"secret":"' + secret + '","secret":"x"}'
    elif corruption == "unsupported_document_version":
        document["schema_version"] = 999
    elif corruption == "bool_document_version":
        document["schema_version"] = True
    elif corruption == "unknown_tag":
        document["data"]["value"]["request"]["type"] = "unknown"
    elif corruption == "extra_tag_field":
        document["data"]["value"]["request"]["unexpected"] = secret
    elif corruption == "missing_field":
        del document["data"]["value"]["request"]["value"]["title"]
    elif corruption == "unknown_model_field":
        document["data"]["value"]["request"]["value"]["unexpected"] = {"type": "str", "value": secret}
    elif corruption == "id_mismatch":
        document["data"]["value"]["request"]["value"]["id"]["value"] = str(uuid4())
    elif corruption == "column_version":
        column_version = 999
    if payload is None:
        payload = json.dumps(document)
    with session_scope(factory) as session:
        row = session.get(DecisionRequestAggregate, item.request.id)
        row.payload = payload
        row.schema_version = column_version
    with pytest.raises(SnapshotFormatError) as error:
        repository.get(item.request.id)
    assert secret not in str(error.value)
    assert error.value.__cause__ is None
    if corruption not in {"id_mismatch", "column_version"}:
        with pytest.raises(SnapshotFormatError) as direct:
            decode_snapshot(payload)
        assert secret not in str(direct.value) and direct.value.__cause__ is None


def test_integrationally_invalid_stored_snapshot_is_rejected(factory, repository):
    item = aggregate()
    repository.add(item)
    invalid = item.model_copy(deep=True)
    invalid.contexts[0].decision_request_id = uuid4()
    with session_scope(factory) as session:
        session.get(DecisionRequestAggregate, item.request.id).payload = encode_snapshot(invalid)
    with pytest.raises(AggregateValidationFailure):
        repository.get(item.request.id)
"""PRISM-LAB relational schema (structured research metadata, Tier 3).

Large payloads (recordings, datasets, model artifacts, reports) are stored in the artifact
store on disk and referenced from `data_artifacts` with checksums (Tier 2/4).
"""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import (JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint, Index)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


TS = DateTime(timezone=True)


# ---------------------------------------------------------------- identity & access
class Role(Base):
    __tablename__ = "roles"
    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text, default="")


class Permission(Base):
    __tablename__ = "permissions"
    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    description: Mapped[str] = mapped_column(Text, default="")


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_name: Mapped[str] = mapped_column(ForeignKey("roles.name", ondelete="CASCADE"), primary_key=True)
    permission_name: Mapped[str] = mapped_column(ForeignKey("permissions.name", ondelete="CASCADE"), primary_key=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("USR"))
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    display_name: Mapped[str] = mapped_column(String(128))
    role_name: Mapped[str] = mapped_column(ForeignKey("roles.name"))
    password_hash: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(16), default="active")  # active, disabled, expired
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True)
    account_expires_at: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)
    last_login_at: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_demo_account: Mapped[bool] = mapped_column(Boolean, default=False)

    role: Mapped[Role] = relationship()


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("SES"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    last_seen_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    expires_at: Mapped[dt.datetime] = mapped_column(TS)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    client_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    workspace_id: Mapped[str | None] = mapped_column(String(32), nullable=True)


class PasswordResetRequest(Base):
    __tablename__ = "password_reset_requests"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("PRR"))
    username: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    requested_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending, issued, used, expired, rejected
    code_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    code_expires_at: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)
    issued_by: Mapped[str | None] = mapped_column(String(32), nullable=True)


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(32))  # demonstration, test, research
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class WorkspaceMember(Base):
    __tablename__ = "workspace_members"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    access_level: Mapped[str] = mapped_column(String(16), default="member")
    last_opened_at: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)


# ---------------------------------------------------------------- scenarios & experiments
class Scenario(Base):
    __tablename__ = "scenarios"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("SCN"))
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text, default="")
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    versions: Mapped[list["ScenarioVersion"]] = relationship(back_populates="scenario", order_by="ScenarioVersion.revision")


class ScenarioVersion(Base):
    __tablename__ = "scenario_versions"
    __table_args__ = (UniqueConstraint("scenario_id", "revision"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    scenario_id: Mapped[str] = mapped_column(ForeignKey("scenarios.id", ondelete="CASCADE"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    parent_version_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft, validated, approved, superseded
    config: Mapped[dict[str, Any]] = mapped_column(JSON)
    config_hash: Mapped[str] = mapped_column(String(128))
    validation_report: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    approved_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    approved_at: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)
    scenario: Mapped[Scenario] = relationship(back_populates="versions")


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("EXP"))
    scenario_id: Mapped[str] = mapped_column(ForeignKey("scenarios.id"), index=True)
    scenario_version_id: Mapped[str] = mapped_column(ForeignKey("scenario_versions.id"))
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(160), default="")
    status: Mapped[str] = mapped_column(String(16), default="CREATED", index=True)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    started_at: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)
    ended_at: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSON)
    config_hash: Mapped[str] = mapped_column(String(128))
    seed: Mapped[int] = mapped_column(BigInteger)
    application_version: Mapped[str] = mapped_column(String(32))
    build_id: Mapped[str] = mapped_column(String(64))
    model_versions: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    dataset_manifests: Mapped[list[Any]] = mapped_column(JSON, default=list)
    recording_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    recording_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sim_time_s: Mapped[float] = mapped_column(Float, default=0.0)
    results: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    limitations: Mapped[list[Any]] = mapped_column(JSON, default=list)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_experiment_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    review_status: Mapped[str] = mapped_column(String(16), default="unreviewed")
    evidence_locked: Mapped[bool] = mapped_column(Boolean, default=False)


class ExperimentEvent(Base):
    __tablename__ = "experiment_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    event_time: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    sim_time_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    layer: Mapped[str] = mapped_column(String(24))  # simulation, quality, fault, advisory, research, crypto, system, audit, bookmark, controller
    kind: Mapped[str] = mapped_column(String(64))
    severity: Mapped[str] = mapped_column(String(16), default="info")
    message: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    pilot_visible: Mapped[bool] = mapped_column(Boolean, default=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


# ---------------------------------------------------------------- data catalogue & observations
class DataSource(Base):
    __tablename__ = "data_sources"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(160))
    family: Mapped[str] = mapped_column(String(64))
    category_group: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text)
    representation: Mapped[str] = mapped_column(String(32))
    schema_version: Mapped[str] = mapped_column(String(16))
    units: Mapped[str] = mapped_column(String(64))
    source_type: Mapped[str] = mapped_column(String(32))
    implementation_status: Mapped[str] = mapped_column(String(64))
    availability: Mapped[str] = mapped_column(String(32))
    timestamp_quality: Mapped[str] = mapped_column(String(64))
    calibration_reference: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dataset_reference: Mapped[str | None] = mapped_column(String(48), nullable=True)
    recording_policy: Mapped[str] = mapped_column(String(64))
    integration_status: Mapped[str] = mapped_column(String(32))
    sample_rate_hz: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_rate_reference: Mapped[str | None] = mapped_column(Text, nullable=True)
    node_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    documentation: Mapped[str] = mapped_column(Text, default="")
    validation_evidence: Mapped[list[Any]] = mapped_column(JSON, default=list)
    limitations: Mapped[str] = mapped_column(Text, default="")


class ObservationMetadata(Base):
    """Retained observation envelopes: quarantined, non-valid and evidence-referenced records."""
    __tablename__ = "observation_metadata"
    observation_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[str] = mapped_column(String(48), index=True)
    schema_version: Mapped[str] = mapped_column(String(16))
    source_type: Mapped[str] = mapped_column(String(32))
    sequence_number: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    measurement_time: Mapped[float | None] = mapped_column(Float, nullable=True)
    received_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    validity: Mapped[str] = mapped_column(String(16), index=True)
    accepted: Mapped[bool] = mapped_column(Boolean)
    quality_flags: Mapped[list[Any]] = mapped_column(JSON, default=list)
    rejection_reasons: Mapped[list[Any]] = mapped_column(JSON, default=list)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    uncertainty: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    calibration_reference: Mapped[str | None] = mapped_column(String(64), nullable=True)
    processing_history: Mapped[list[Any]] = mapped_column(JSON, default=list)
    retained_reason: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class DataArtifact(Base):
    __tablename__ = "data_artifacts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("ART"))
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(32))  # recording, dataset, model, report, evidence_package, test_artifact
    file_type: Mapped[str] = mapped_column(String(32))
    relative_path: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha384: Mapped[str] = mapped_column(String(96))
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    producer: Mapped[str] = mapped_column(String(64))
    experiment_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    access_classification: Mapped[str] = mapped_column(String(32), default="LAB-SYNTHETIC")
    retention_class: Mapped[str] = mapped_column(String(32), default="versioned")
    verification_status: Mapped[str] = mapped_column(String(24), default="unverified")
    protected: Mapped[bool] = mapped_column(Boolean, default=False)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(64))
    fixture_family: Mapped[str] = mapped_column(String(32))
    dataset_version: Mapped[str] = mapped_column(String(16))
    generator_version: Mapped[str] = mapped_column(String(16))
    schema_version: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    seed: Mapped[int] = mapped_column(BigInteger)
    duration_s: Mapped[float] = mapped_column(Float)
    format: Mapped[str] = mapped_column(String(32))
    record_count: Mapped[int] = mapped_column(BigInteger)
    expected_payload_bytes: Mapped[int] = mapped_column(BigInteger)
    actual_file_bytes: Mapped[int] = mapped_column(BigInteger)
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON)
    integrity_sha384: Mapped[str] = mapped_column(String(96))
    status: Mapped[str] = mapped_column(String(16), default="registered")  # registered, validated, approved, rejected
    validation_report: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    artifact_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    approved_by: Mapped[str | None] = mapped_column(String(32), nullable=True)


class ValidationResult(Base):
    __tablename__ = "validation_results"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    subject_type: Mapped[str] = mapped_column(String(32))
    subject_id: Mapped[str] = mapped_column(String(64), index=True)
    check_id: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(16))  # PASS, FAIL, NOT_RUN, BLOCKED
    detail: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    executed_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    executed_by: Mapped[str | None] = mapped_column(String(32), nullable=True)


# ---------------------------------------------------------------- fault tests
class FaultTestCase(Base):
    __tablename__ = "fault_test_cases"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    category: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text)
    default_intensity: Mapped[int] = mapped_column(Integer, default=50)
    default_duration_s: Mapped[int] = mapped_column(Integer, default=15)
    target_kind: Mapped[str] = mapped_column(String(32))  # source, node, service, recording, compute
    expected_detection: Mapped[str] = mapped_column(Text)


class FaultTestResult(Base):
    __tablename__ = "fault_test_results"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("FTR"))
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    test_case_id: Mapped[str] = mapped_column(ForeignKey("fault_test_cases.id"))
    initiated_by: Mapped[str] = mapped_column(String(32))
    target: Mapped[str] = mapped_column(String(64))
    intensity_pct: Mapped[int] = mapped_column(Integer)
    duration_s: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    sim_start_s: Mapped[float] = mapped_column(Float)
    ended_at: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)
    sim_end_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active")  # active, completed, cleared
    affected_records: Mapped[int] = mapped_column(Integer, default=0)
    detected_records: Mapped[int] = mapped_column(Integer, default=0)
    detection: Mapped[str | None] = mapped_column(Text, nullable=True)
    containment: Mapped[str | None] = mapped_column(Text, nullable=True)
    notification: Mapped[str | None] = mapped_column(Text, nullable=True)
    recovery: Mapped[str | None] = mapped_column(Text, nullable=True)
    observations: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


# ---------------------------------------------------------------- AI / model governance
class ModelRegistry(Base):
    __tablename__ = "model_registry"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    purpose: Mapped[str] = mapped_column(Text)
    intended_use: Mapped[str] = mapped_column(Text)
    limitations: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    active_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class TrainingDataset(Base):
    __tablename__ = "training_datasets"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    model_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    purpose: Mapped[str] = mapped_column(String(16))  # training, evaluation
    source_description: Mapped[str] = mapped_column(Text)
    source_refs: Mapped[list[Any]] = mapped_column(JSON, default=list)
    record_count: Mapped[int] = mapped_column(Integer)
    positive_count: Mapped[int] = mapped_column(Integer)
    feature_names: Mapped[list[Any]] = mapped_column(JSON)
    quality_report: Mapped[dict[str, Any]] = mapped_column(JSON)
    review_status: Mapped[str] = mapped_column(String(16), default="pending")  # pending, accepted, rejected
    artifact_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sha384: Mapped[str] = mapped_column(String(96))
    seed: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    model_id: Mapped[str] = mapped_column(ForeignKey("model_registry.id"), index=True)
    version: Mapped[str] = mapped_column(String(16))
    architecture: Mapped[str] = mapped_column(String(128))
    parameter_count: Mapped[int] = mapped_column(Integer)
    training_dataset_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    evaluation_dataset_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    training_config: Mapped[dict[str, Any]] = mapped_column(JSON)
    artifact_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    artifact_sha384: Mapped[str] = mapped_column(String(96))
    runtime_requirements: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="candidate")  # candidate, evaluated, approval_requested, approved, rejected, archived
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    parent_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    findings: Mapped[str | None] = mapped_column(Text, nullable=True)
    deployment_history: Mapped[list[Any]] = mapped_column(JSON, default=list)


class ModelEvaluation(Base):
    __tablename__ = "model_evaluations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("EVAL"))
    model_version_id: Mapped[str] = mapped_column(ForeignKey("model_versions.id"), index=True)
    evaluation_dataset_id: Mapped[str] = mapped_column(String(48))
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON)
    confusion: Mapped[dict[str, Any]] = mapped_column(JSON)
    undefined_metrics: Mapped[list[Any]] = mapped_column(JSON, default=list)
    environment: Mapped[dict[str, Any]] = mapped_column(JSON)
    executed_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    executed_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    passed_gate: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    gate_detail: Mapped[str | None] = mapped_column(Text, nullable=True)


# ---------------------------------------------------------------- benchmarks
class BenchmarkDefinition(Base):
    __tablename__ = "benchmark_definitions"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    problem_class: Mapped[str] = mapped_column(String(32))  # qubo-random, maxcut, partition, knapsack, assignment, navigation
    domain: Mapped[str] = mapped_column(String(16), default="qio")  # qio, navigation, fusion
    size: Mapped[int] = mapped_column(Integer)
    seed: Mapped[int] = mapped_column(BigInteger)
    instance: Mapped[dict[str, Any]] = mapped_column(JSON)
    instance_sha384: Mapped[str] = mapped_column(String(96))
    reference_solution: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)


class BenchmarkRun(Base):
    __tablename__ = "benchmark_runs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("RUN"))
    benchmark_id: Mapped[str] = mapped_column(ForeignKey("benchmark_definitions.id"), index=True)
    domain: Mapped[str] = mapped_column(String(16))
    methods: Mapped[list[Any]] = mapped_column(JSON)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON)
    repetitions: Mapped[int] = mapped_column(Integer)
    base_seed: Mapped[int] = mapped_column(BigInteger)
    runtime_limit_s: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued, running, completed, failed
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    started_at: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)
    finished_at: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    environment: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    experiment_id: Mapped[str | None] = mapped_column(String(32), nullable=True)


class BenchmarkMetric(Base):
    __tablename__ = "benchmark_metrics"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("benchmark_runs.id", ondelete="CASCADE"), index=True)
    method: Mapped[str] = mapped_column(String(64))
    method_version: Mapped[str] = mapped_column(String(16))
    repetition: Mapped[int] = mapped_column(Integer)
    seed: Mapped[int] = mapped_column(BigInteger)
    objective: Mapped[float | None] = mapped_column(Float, nullable=True)
    feasible: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    wall_time_ms: Mapped[float] = mapped_column(Float)
    cpu_time_ms: Mapped[float] = mapped_column(Float)
    preprocessing_ms: Mapped[float] = mapped_column(Float, default=0.0)
    peak_memory_kb: Mapped[float] = mapped_column(Float)
    iterations: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    gap_to_reference: Mapped[float | None] = mapped_column(Float, nullable=True)
    solution: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


# ---------------------------------------------------------------- advisories
class DecisionReceipt(Base):
    __tablename__ = "decision_receipts"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    receipt_id: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    sim_time_s: Mapped[float] = mapped_column(Float)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    advisory_category: Mapped[str] = mapped_column(String(48))
    advisory_type: Mapped[str] = mapped_column(String(48))
    severity: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200))
    subsystem: Mapped[str | None] = mapped_column(String(48), nullable=True)
    observations: Mapped[list[Any]] = mapped_column(JSON)
    evidence_ids: Mapped[list[Any]] = mapped_column(JSON)
    missing_information: Mapped[list[Any]] = mapped_column(JSON)
    data_quality_limitations: Mapped[list[Any]] = mapped_column(JSON)
    model_id: Mapped[str] = mapped_column(String(48))
    model_version: Mapped[str] = mapped_column(String(16))
    independent_validation: Mapped[dict[str, Any]] = mapped_column(JSON)
    explanation: Mapped[str] = mapped_column(Text)
    uncertainty: Mapped[str] = mapped_column(Text)
    extensions: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    option_reviews: Mapped[list[Any] | None] = mapped_column(JSON, nullable=True)
    review_status: Mapped[str] = mapped_column(String(16), default="pending")
    reviewer_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reviewed_at: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)
    review_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    acknowledged_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    acknowledged_at: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)
    record_hash: Mapped[str] = mapped_column(String(96))
    cleared_at_sim_s: Mapped[float | None] = mapped_column(Float, nullable=True)


class EcopInteraction(Base):
    __tablename__ = "ecop_interactions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("ECQ"))
    experiment_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    user_id: Mapped[str] = mapped_column(String(32))
    question: Mapped[str] = mapped_column(Text)
    intent: Mapped[str] = mapped_column(String(48))
    answer: Mapped[dict[str, Any]] = mapped_column(JSON)
    model_id: Mapped[str] = mapped_column(String(48))
    model_version: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    sim_time_s: Mapped[float | None] = mapped_column(Float, nullable=True)


# ---------------------------------------------------------------- cryptography
class CryptographicKey(Base):
    """Non-secret key metadata. Private material lives encrypted in the keystore; never in the DB."""
    __tablename__ = "cryptographic_keys"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("KEY"))
    algorithm: Mapped[str] = mapped_column(String(16))  # ML-DSA, ML-KEM, AES-GCM
    parameter_set: Mapped[str] = mapped_column(String(16))
    standard_reference: Mapped[str] = mapped_column(String(64))
    usage: Mapped[str] = mapped_column(String(64))
    owner_id: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    expires_at: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)
    storage_reference: Mapped[str] = mapped_column(String(128))
    lifecycle_status: Mapped[str] = mapped_column(String(16), default="active")  # active, expired, revoked, retired
    public_key_fingerprint: Mapped[str] = mapped_column(String(96))
    public_key_size: Mapped[int] = mapped_column(Integer)
    public_key_b64: Mapped[str] = mapped_column(Text)
    policy_reference: Mapped[str] = mapped_column(String(64), default="PRISM-LAB-KEY-POLICY-1")
    implementation: Mapped[str] = mapped_column(String(64))
    history: Mapped[list[Any]] = mapped_column(JSON, default=list)


class SignatureRecord(Base):
    __tablename__ = "signature_records"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("SIG"))
    artifact_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    subject_description: Mapped[str] = mapped_column(Text)
    key_id: Mapped[str] = mapped_column(String(32))
    algorithm: Mapped[str] = mapped_column(String(16))
    parameter_set: Mapped[str] = mapped_column(String(16))
    message_sha384: Mapped[str] = mapped_column(String(96))
    signature_b64: Mapped[str] = mapped_column(Text)
    signature_size: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    created_by: Mapped[str] = mapped_column(String(32))
    sign_time_ms: Mapped[float] = mapped_column(Float)
    last_verification: Mapped[str | None] = mapped_column(String(16), nullable=True)
    last_verified_at: Mapped[dt.datetime | None] = mapped_column(TS, nullable=True)


class CryptoTestRun(Base):
    __tablename__ = "crypto_test_runs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("CTR"))
    executed_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    executed_by: Mapped[str] = mapped_column(String(32))
    implementation: Mapped[str] = mapped_column(String(64))
    results: Mapped[list[Any]] = mapped_column(JSON)
    passed: Mapped[int] = mapped_column(Integer)
    failed: Mapped[int] = mapped_column(Integer)
    environment: Mapped[dict[str, Any]] = mapped_column(JSON)


class SecurityEvent(Base):
    __tablename__ = "security_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_time: Mapped[dt.datetime] = mapped_column(TS, default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(64))
    severity: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[str] = mapped_column(Text)
    resource_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(48), nullable=True)


# ---------------------------------------------------------------- audit & governance
class AuditEvent(Base):
    """Append-only, hash-chained audit trail. UPDATE/DELETE blocked by DB trigger (migration 0001)."""
    __tablename__ = "audit_events"
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    event_time: Mapped[dt.datetime] = mapped_column(TS, index=True)
    actor_id: Mapped[str] = mapped_column(String(32), index=True)
    actor_role: Mapped[str] = mapped_column(String(32))
    actor_kind: Mapped[str] = mapped_column(String(16))  # user, system, anonymous
    workspace_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    resource_type: Mapped[str] = mapped_column(String(32), index=True)
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    outcome: Mapped[str] = mapped_column(String(16), index=True)  # success, failure, denied
    reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    application_version: Mapped[str] = mapped_column(String(32))
    evidence_reference: Mapped[str | None] = mapped_column(String(96), nullable=True)
    experiment_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(96))
    record_hash: Mapped[str] = mapped_column(String(96))


class ApprovalRecord(Base):
    __tablename__ = "approval_records"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("APR"))
    subject_type: Mapped[str] = mapped_column(String(32))
    subject_id: Mapped[str] = mapped_column(String(64), index=True)
    decision: Mapped[str] = mapped_column(String(16))  # requested, approved, rejected
    reason: Mapped[str] = mapped_column(Text, default="")
    actor_id: Mapped[str] = mapped_column(String(32))
    actor_role: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class ReportRegistry(Base):
    __tablename__ = "report_registry"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("RPT"))
    kind: Mapped[str] = mapped_column(String(32))  # evidence_package, experiment_report, validation_report
    title: Mapped[str] = mapped_column(String(200))
    experiment_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    artifact_id: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    created_by: Mapped[str] = mapped_column(String(32))
    classification: Mapped[str] = mapped_column(String(48), default="LAB-SYNTHETIC / NON-OPERATIONAL")
    contents: Mapped[list[Any]] = mapped_column(JSON, default=list)
    signature_id: Mapped[str | None] = mapped_column(String(32), nullable=True)


class Bookmark(Base):
    __tablename__ = "bookmarks"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("BMK"))
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    sim_time_s: Mapped[float] = mapped_column(Float)
    label: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class DeploymentVersion(Base):
    __tablename__ = "deployment_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    application_version: Mapped[str] = mapped_column(String(32))
    build_id: Mapped[str] = mapped_column(String(64))
    environment: Mapped[str] = mapped_column(String(32))
    profile: Mapped[str] = mapped_column(String(32))
    schema_revision: Mapped[str] = mapped_column(String(32))
    components: Mapped[dict[str, Any]] = mapped_column(JSON)
    first_seen_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    last_seen_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class SystemHealthRecord(Base):
    __tablename__ = "system_health_records"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    recorded_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow, index=True)
    cpu_percent: Mapped[float] = mapped_column(Float)
    memory_percent: Mapped[float] = mapped_column(Float)
    process_rss_mb: Mapped[float] = mapped_column(Float)
    disk_free_mb: Mapped[float] = mapped_column(Float)
    gpu: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    db_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    api_p50_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    api_p95_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    api_requests: Mapped[int] = mapped_column(Integer, default=0)
    api_errors: Mapped[int] = mapped_column(Integer, default=0)
    active_runtimes: Mapped[int] = mapped_column(Integer, default=0)
    sim_tick_p95_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    services: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class NavigationGraph(Base):
    __tablename__ = "navigation_graphs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("NAV"))
    name: Mapped[str] = mapped_column(String(128))
    seed: Mapped[int] = mapped_column(BigInteger)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    parent_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    graph: Mapped[dict[str, Any]] = mapped_column(JSON)
    graph_sha384: Mapped[str] = mapped_column(String(96))
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    change_log: Mapped[list[Any]] = mapped_column(JSON, default=list)


class FusionEvaluation(Base):
    __tablename__ = "fusion_evaluations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("FUS"))
    dataset_id: Mapped[str] = mapped_column(String(48))
    dataset_sha384: Mapped[str] = mapped_column(String(96))
    methods: Mapped[list[Any]] = mapped_column(JSON)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON)
    algorithm_versions: Mapped[dict[str, Any]] = mapped_column(JSON)
    seed: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16))
    results: Mapped[dict[str, Any]] = mapped_column(JSON)
    assumption_checks: Mapped[list[Any]] = mapped_column(JSON)
    runtime_ms: Mapped[float] = mapped_column(Float)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)


class TerrainRevision(Base):
    """A versioned fictional terrain world spec. Built-in worlds are seeded as revision 1; engineers add presets."""
    __tablename__ = "terrain_revisions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("TRN"))
    world_id: Mapped[str] = mapped_column(String(48), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(128))
    biome: Mapped[str] = mapped_column(String(32))
    seed: Mapped[int] = mapped_column(BigInteger)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    generator_version: Mapped[str] = mapped_column(String(16))
    spec_hash: Mapped[str] = mapped_column(String(96))
    world_sha384: Mapped[str] = mapped_column(String(96))
    measured_bytes: Mapped[int] = mapped_column(BigInteger)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="registered")
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    __table_args__ = (UniqueConstraint("world_id", "revision", name="uq_terrain_world_revision"),)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    key: Mapped[str] = mapped_column(String(96), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32))
    endpoint: Mapped[str] = mapped_column(String(128))
    response: Mapped[dict[str, Any]] = mapped_column(JSON)
    status_code: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


Index("ix_exp_events_exp_time", ExperimentEvent.experiment_id, ExperimentEvent.sim_time_s)

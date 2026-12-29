from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class CheckStatus(StrEnum):
    """Deterministic status for an individual readiness check."""

    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"


class ReadinessDecision(StrEnum):
    """Aggregate deployment readiness gate decision."""

    READY = "READY"
    BLOCKED = "BLOCKED"
    UNKNOWN = "UNKNOWN"


class ArtifactVerificationStatus(StrEnum):
    """Verification status for artifact/image identity checks."""

    VERIFIED = "VERIFIED"
    MISMATCH = "MISMATCH"
    UNVERIFIED = "UNVERIFIED"
    NOT_REQUIRED = "NOT_REQUIRED"


@dataclass(frozen=True)
class FreshnessPolicy:
    """Evidence freshness policy for readiness evaluation."""

    max_age_seconds: int = 86400

    def __post_init__(self) -> None:
        if type(self.max_age_seconds) is not int or self.max_age_seconds <= 0:
            raise ValueError("max_age_seconds must be a positive integer.")

    def to_dict(self) -> dict[str, Any]:
        return {"max_age_seconds": self.max_age_seconds}


@dataclass(frozen=True)
class HealthTargetConfig:
    """Operator-configured HTTP health check target."""

    name: str
    url: str
    expected_status: int = 200
    timeout_seconds: float = 5.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "url": self.url,
            "expected_status": self.expected_status,
            "timeout_seconds": self.timeout_seconds,
        }


@dataclass(frozen=True)
class DeploymentTargetConfig:
    """Operator-controlled deployment readiness target policy."""

    name: str
    application: str
    environment: str
    required_containers: tuple[str, ...]
    health_target: str
    github_owner: str | None = None
    github_repo: str | None = None
    github_workflow: str | None = None
    github_branch: str | None = None
    expected_commit_sha: str | None = None
    expected_image: str | None = None
    require_artifact_identity: bool = False
    freshness_policy: FreshnessPolicy = field(default_factory=FreshnessPolicy)
    gate_type: str = "running_candidate_promotion"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "application": self.application,
            "environment": self.environment,
            "gate_type": self.gate_type,
            "github_owner": self.github_owner,
            "github_repo": self.github_repo,
            "github_workflow": self.github_workflow,
            "github_branch": self.github_branch,
            "expected_commit_sha": self.expected_commit_sha,
            "required_containers": list(self.required_containers),
            "expected_image": self.expected_image,
            "require_artifact_identity": self.require_artifact_identity,
            "health_target": self.health_target,
            "freshness_policy": self.freshness_policy.to_dict(),
        }


@dataclass(frozen=True)
class HttpHealthCheckResult:
    """Result of probing an approved HTTP health target."""

    target_name: str
    url: str
    status: CheckStatus
    expected_status: int
    actual_status: int | None
    latency_ms: float | None
    checked_at: str
    reason: str
    error_code: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_name": self.target_name,
            "url": self.url,
            "status": self.status.value,
            "expected_status": self.expected_status,
            "actual_status": self.actual_status,
            "latency_ms": self.latency_ms,
            "checked_at": self.checked_at,
            "error_code": self.error_code,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class CheckResult:
    """Normalized result for one mandatory readiness check."""

    name: str
    status: CheckStatus
    reason: str
    checked_at: str
    evidence_timestamp: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status.value,
            "reason": self.reason,
            "checked_at": self.checked_at,
            "evidence_timestamp": self.evidence_timestamp,
            "evidence": self.evidence,
        }


@dataclass(frozen=True)
class ReadinessEvaluationResult:
    """Aggregate deterministic deployment readiness decision."""

    target: str
    application: str
    environment: str
    gate_type: str
    evaluation_timestamp: str
    decision: ReadinessDecision
    deployment_ready: bool
    checks: dict[str, CheckResult]
    blocking_reasons: tuple[str, ...]
    missing_or_inconclusive: tuple[str, ...]
    recommended_next_steps: tuple[str, ...]
    policy: dict[str, Any]
    artifact_identity: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "application": self.application,
            "environment": self.environment,
            "gate_type": self.gate_type,
            "evaluation_timestamp": self.evaluation_timestamp,
            "decision": self.decision.value,
            "deployment_ready": self.deployment_ready,
            "checks": {name: check.to_dict() for name, check in self.checks.items()},
            "blocking_reasons": list(self.blocking_reasons),
            "missing_or_inconclusive": list(self.missing_or_inconclusive),
            "recommended_next_steps": list(self.recommended_next_steps),
            "policy": self.policy,
            "artifact_identity": self.artifact_identity,
        }

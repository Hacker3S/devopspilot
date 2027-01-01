from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class IncidentSeverity(StrEnum):
    """Deterministic incident severity based on observed impact evidence."""

    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    UNKNOWN = "UNKNOWN"


class HypothesisConfidence(StrEnum):
    """Evidence strength for a root cause hypothesis (not statistical probability)."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class IncidentStatus(StrEnum):
    """Overall incident investigation status."""

    ACTIVE_INCIDENT = "ACTIVE_INCIDENT"
    DEGRADED = "DEGRADED"
    CI_CD_FAILURE_ONLY = "CI_CD_FAILURE_ONLY"
    NO_ACTIVE_INCIDENT = "NO_ACTIVE_INCIDENT"
    INCONCLUSIVE = "INCONCLUSIVE"


@dataclass(frozen=True)
class LogFinding:
    """Structured finding for a recognized log error signature."""

    category: str
    occurrence_count: int
    excerpts: tuple[str, ...] = ()
    timestamps: tuple[str, ...] = ()
    has_undated_matches: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "occurrence_count": self.occurrence_count,
            "excerpts": list(self.excerpts),
            "timestamps": list(self.timestamps),
            "has_undated_matches": self.has_undated_matches,
        }


@dataclass(frozen=True)
class LogAnalysisResult:
    """Sanitized, bounded container log analysis summary."""

    container: str
    lines_analyzed: int
    bytes_collected: int
    truncated: bool
    incomplete: bool
    redaction_count: int
    findings: tuple[LogFinding, ...]
    undated_finding_count: int
    collected_at: str
    redaction_disclaimer: str = (
        "Pattern-based secret redaction reduces exposure risk but cannot "
        "guarantee removal of every possible sensitive value."
    )
    collection_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "container": self.container,
            "lines_analyzed": self.lines_analyzed,
            "bytes_collected": self.bytes_collected,
            "truncated": self.truncated,
            "incomplete": self.incomplete,
            "redaction_count": self.redaction_count,
            "redaction_disclaimer": self.redaction_disclaimer,
            "findings": [finding.to_dict() for finding in self.findings],
            "undated_finding_count": self.undated_finding_count,
            "collected_at": self.collected_at,
            "collection_error": self.collection_error,
        }


@dataclass(frozen=True)
class EvidenceRecord:
    """Normalized observation record from a single external source."""

    evidence_id: str
    source: str
    status: str
    observation_type: str
    collected_at: str
    summary: str
    timestamp: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "source": self.source,
            "status": self.status,
            "observation_type": self.observation_type,
            "timestamp": self.timestamp,
            "collected_at": self.collected_at,
            "summary": self.summary,
            "details": self.details,
        }


@dataclass(frozen=True)
class TimelineEvent:
    """Chronological UTC-normalized event in an incident investigation."""

    timestamp: str
    source: str
    event_type: str
    description: str
    timestamp_kind: str
    evidence_id: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "source": self.source,
            "event_type": self.event_type,
            "description": self.description,
            "timestamp_kind": self.timestamp_kind,
            "evidence_id": self.evidence_id,
        }


@dataclass(frozen=True)
class RootCauseHypothesis:
    """Ranked root cause hypothesis grounded in evidence IDs."""

    hypothesis_id: str
    cause_category: str
    explanation: str
    confidence: HypothesisConfidence
    supporting_evidence_ids: tuple[str, ...]
    contradictory_evidence: tuple[str, ...] = ()
    additional_evidence_needed: tuple[str, ...] = ()
    recommended_steps: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "hypothesis_id": self.hypothesis_id,
            "cause_category": self.cause_category,
            "explanation": self.explanation,
            "confidence": self.confidence.value,
            "supporting_evidence_ids": list(self.supporting_evidence_ids),
            "contradictory_evidence": list(self.contradictory_evidence),
            "additional_evidence_needed": list(self.additional_evidence_needed),
            "recommended_steps": list(self.recommended_steps),
        }


@dataclass(frozen=True)
class RecoveryRecommendation:
    """Non-destructive, human-approved recovery or investigation step."""

    priority: int
    action: str
    rationale: str
    requires_human_approval: bool = True
    destructive: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "priority": self.priority,
            "action": self.action,
            "rationale": self.rationale,
            "requires_human_approval": self.requires_human_approval,
            "destructive": self.destructive,
        }


@dataclass(frozen=True)
class IncidentReport:
    """Complete deterministic incident investigation report."""

    investigation_id: str
    target: str
    application: str
    environment: str
    evaluation_timestamp: str
    incident_status: IncidentStatus
    severity: IncidentSeverity
    severity_rationale: str
    evidence_completeness: dict[str, Any]
    observed_symptoms: tuple[str, ...]
    evidence_records: tuple[EvidenceRecord, ...]
    timeline: tuple[TimelineEvent, ...]
    undated_observations: tuple[str, ...]
    hypotheses: tuple[RootCauseHypothesis, ...]
    contradictory_or_missing_evidence: tuple[str, ...]
    recommendations: tuple[RecoveryRecommendation, ...]
    automatic_recovery: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "investigation_id": self.investigation_id,
            "target": self.target,
            "application": self.application,
            "environment": self.environment,
            "evaluation_timestamp": self.evaluation_timestamp,
            "incident_status": self.incident_status.value,
            "severity": self.severity.value,
            "severity_rationale": self.severity_rationale,
            "evidence_completeness": self.evidence_completeness,
            "observed_symptoms": list(self.observed_symptoms),
            "evidence_records": [r.to_dict() for r in self.evidence_records],
            "timeline": [e.to_dict() for e in self.timeline],
            "undated_observations": list(self.undated_observations),
            "hypotheses": [h.to_dict() for h in self.hypotheses],
            "contradictory_or_missing_evidence": list(
                self.contradictory_or_missing_evidence
            ),
            "recommendations": [r.to_dict() for r in self.recommendations],
            "automatic_recovery": self.automatic_recovery,
        }

from mcp.types import CallToolResult

from devopspilot.clients.docker_client import (
    DEFAULT_LOG_LOOKBACK_MINUTES,
    DEFAULT_LOG_TAIL,
    MAX_LOG_BYTES,
    DockerClient,
)
from devopspilot.config import get_deployment_target, get_health_target
from devopspilot.error_handler import build_mcp_error, build_mcp_success
from devopspilot.exceptions import InputValidationError
from devopspilot.services.incident_service import (
    build_incident_timeline,
    collect_incident_evidence,
    collect_target_container_logs,
    evaluate_incident,
)


def _validate_symptom(symptom: str | None) -> str | None:
    if symptom is None:
        return None
    if not isinstance(symptom, str):
        raise InputValidationError("symptom must be a string.")
    if len(symptom) > 500:
        raise InputValidationError("symptom must be at most 500 characters.")
    return symptom


def analyze_container_logs(
    target: str,
    tail: int = DEFAULT_LOG_TAIL,
    lookback_minutes: int = DEFAULT_LOG_LOOKBACK_MINUTES,
) -> CallToolResult:
    """Return bounded, sanitized log findings for an approved deployment target."""

    try:
        deployment_target = get_deployment_target(target)
        DockerClient._validate_log_params(tail, lookback_minutes, MAX_LOG_BYTES)
        analyses = collect_target_container_logs(
            deployment_target,
            tail=tail,
            lookback_minutes=lookback_minutes,
        )
        payload = {
            "target": deployment_target.name,
            "application": deployment_target.application,
            "environment": deployment_target.environment,
            "tail": tail,
            "lookback_minutes": lookback_minutes,
            "containers": {name: res.to_dict() for name, res in analyses.items()},
        }
        return build_mcp_success(payload, source="docker_logs")
    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)


def get_incident_timeline(
    target: str,
    run_id: int | None = None,
) -> CallToolResult:
    """Return chronological UTC-normalized observations and evidence limitations."""

    try:
        deployment_target = get_deployment_target(target)
        health_target = get_health_target(deployment_target.health_target)
        collected = collect_incident_evidence(
            deployment_target,
            health_target,
            run_id=run_id,
        )
        timeline, undated = build_incident_timeline(collected)
        payload = {
            "target": deployment_target.name,
            "application": deployment_target.application,
            "environment": deployment_target.environment,
            "evaluation_timestamp": collected["evaluation_timestamp"],
            "timeline": [event.to_dict() for event in timeline],
            "undated_observations": list(undated),
            "limitations": (
                "HTTP health probes reflect observation time, not incident start time; "
                "undated log entries are excluded from chronological ordering."
            ),
        }
        return build_mcp_success(payload, source="incident_investigation")
    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)


def diagnose_incident(
    target: str,
    symptom: str | None = None,
    run_id: int | None = None,
) -> CallToolResult:
    """Collect multi-source evidence and return a structured incident report."""

    try:
        validated_symptom = _validate_symptom(symptom)
        deployment_target = get_deployment_target(target)
        health_target = get_health_target(deployment_target.health_target)
        collected = collect_incident_evidence(
            deployment_target,
            health_target,
            run_id=run_id,
        )
        report = evaluate_incident(
            deployment_target,
            collected,
            symptom=validated_symptom,
        )
        return build_mcp_success(report.to_dict(), source="incident_investigation")
    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)


def recommend_incident_recovery(
    target: str,
    symptom: str | None = None,
    run_id: int | None = None,
) -> CallToolResult:
    """Return evidence-based, non-destructive recovery recommendations."""

    try:
        validated_symptom = _validate_symptom(symptom)
        deployment_target = get_deployment_target(target)
        health_target = get_health_target(deployment_target.health_target)
        collected = collect_incident_evidence(
            deployment_target,
            health_target,
            run_id=run_id,
        )
        report = evaluate_incident(
            deployment_target,
            collected,
            symptom=validated_symptom,
        )
        payload = {
            "investigation_id": report.investigation_id,
            "target": report.target,
            "application": report.application,
            "environment": report.environment,
            "evaluation_timestamp": report.evaluation_timestamp,
            "incident_status": report.incident_status.value,
            "severity": report.severity.value,
            "hypotheses": [h.to_dict() for h in report.hypotheses],
            "recommendations": [r.to_dict() for r in report.recommendations],
            "automatic_recovery": False,
        }
        return build_mcp_success(payload, source="incident_investigation")
    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)

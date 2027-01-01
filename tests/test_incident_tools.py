from datetime import UTC, datetime
from unittest.mock import patch

from devopspilot.models.incident import (
    EvidenceRecord,
    HypothesisConfidence,
    IncidentReport,
    IncidentSeverity,
    IncidentStatus,
    LogAnalysisResult,
    RecoveryRecommendation,
    RootCauseHypothesis,
    TimelineEvent,
)
from devopspilot.models.readiness import DeploymentTargetConfig, HealthTargetConfig
from devopspilot.prompts.diagnostic_prompts import investigate_incident
from devopspilot.server import mcp
from devopspilot.tools.incident_tools import (
    analyze_container_logs,
    diagnose_incident,
    get_incident_timeline,
    recommend_incident_recovery,
)


def _sample_target() -> DeploymentTargetConfig:
    return DeploymentTargetConfig(
        name="devopspilot-local",
        application="devopspilot",
        environment="development",
        required_containers=("devopspilot-healthy",),
        health_target="local-app",
    )


def _sample_report() -> IncidentReport:
    ts = datetime(2027, 1, 1, 12, 0, 0, tzinfo=UTC).isoformat()
    return IncidentReport(
        investigation_id="inc-1234567890ab",
        target="devopspilot-local",
        application="devopspilot",
        environment="development",
        evaluation_timestamp=ts,
        incident_status=IncidentStatus.NO_ACTIVE_INCIDENT,
        severity=IncidentSeverity.LOW,
        severity_rationale="All checks pass.",
        evidence_completeness={
            "total_sources": 4,
            "available_sources": 4,
            "is_complete": True,
        },
        observed_symptoms=(),
        evidence_records=(
            EvidenceRecord(
                evidence_id="ev-docker-containers",
                source="docker_engine",
                status="AVAILABLE",
                observation_type="confirmed_fact",
                collected_at=ts,
                summary="Healthy",
            ),
        ),
        timeline=(
            TimelineEvent(
                timestamp=ts,
                source="incident_detective",
                event_type="incident_evaluation",
                description="Evaluated",
                timestamp_kind="observation_time",
                evidence_id="ev-docker-containers",
            ),
        ),
        undated_observations=(),
        hypotheses=(
            RootCauseHypothesis(
                hypothesis_id="hyp-no-incident",
                cause_category="no_active_incident",
                explanation="Healthy",
                confidence=HypothesisConfidence.HIGH,
                supporting_evidence_ids=("ev-docker-containers",),
            ),
        ),
        contradictory_or_missing_evidence=(),
        recommendations=(
            RecoveryRecommendation(
                priority=1,
                action="Continue monitoring",
                rationale="Healthy",
                requires_human_approval=False,
                destructive=False,
            ),
        ),
        automatic_recovery=False,
    )


def test_incident_tools_validation_and_responses():
    # Unknown target rejected
    err = analyze_container_logs("unknown-target")
    assert err.is_error is True
    assert err.structured_content["error"]["code"] == "READINESS_TARGET_ERROR"

    # Over-long symptom rejected
    err_sym = diagnose_incident("devopspilot-local", symptom="x" * 501)
    assert err_sym.is_error is True
    assert err_sym.structured_content["error"]["code"] == "INVALID_INPUT"

    target = _sample_target()
    health = HealthTargetConfig(name="local-app", url="http://127.0.0.1:8080/health")
    log_res = LogAnalysisResult(
        container="devopspilot-healthy",
        lines_analyzed=10,
        bytes_collected=200,
        truncated=False,
        incomplete=False,
        redaction_count=0,
        findings=(),
        undated_finding_count=0,
        collected_at="2027-01-01T12:00:00+00:00",
    )

    with (
        patch(
            "devopspilot.tools.incident_tools.get_deployment_target",
            return_value=target,
        ),
        patch(
            "devopspilot.tools.incident_tools.collect_target_container_logs",
            return_value={"devopspilot-healthy": log_res},
        ),
    ):
        logs_tool = analyze_container_logs("devopspilot-local")
    assert logs_tool.is_error is False
    assert logs_tool.structured_content["_security"]["source"] == "docker_logs"

    report = _sample_report()
    fake_collected = {
        "evaluation_timestamp": report.evaluation_timestamp,
    }
    with (
        patch(
            "devopspilot.tools.incident_tools.get_deployment_target",
            return_value=target,
        ),
        patch(
            "devopspilot.tools.incident_tools.get_health_target", return_value=health
        ),
        patch(
            "devopspilot.tools.incident_tools.collect_incident_evidence",
            return_value=fake_collected,
        ),
        patch(
            "devopspilot.tools.incident_tools.build_incident_timeline",
            return_value=(report.timeline, ()),
        ),
        patch(
            "devopspilot.tools.incident_tools.evaluate_incident",
            return_value=report,
        ),
    ):
        tl_res = get_incident_timeline("devopspilot-local")
        diag_res = diagnose_incident("devopspilot-local", symptom="HTTP 500")
        rec_res = recommend_incident_recovery("devopspilot-local", symptom="HTTP 500")

    assert tl_res.is_error is False
    assert tl_res.structured_content["_security"]["source"] == "incident_investigation"
    assert diag_res.is_error is False
    assert diag_res.structured_content["automatic_recovery"] is False
    assert rec_res.is_error is False
    assert rec_res.structured_content["automatic_recovery"] is False


def test_incident_prompt_and_25_mcp_capabilities():
    prompt = investigate_incident("devopspilot", "HTTP 503")
    assert "diagnose_incident" in prompt
    assert "analyze_container_logs" in prompt
    assert "get_incident_timeline" in prompt
    assert "recommend_incident_recovery" in prompt

    tools = mcp._tool_manager.list_tools()
    resources = mcp._resource_manager.list_resources()
    prompts = mcp._prompt_manager.list_prompts()
    assert len(tools) == 19
    assert len(resources) == 3
    assert len(prompts) == 3
    assert len(tools) + len(resources) + len(prompts) == 25

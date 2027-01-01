from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from devopspilot.clients.docker_client import (
    DEFAULT_LOG_LOOKBACK_MINUTES,
    DEFAULT_LOG_TAIL,
    DockerClient,
)
from devopspilot.clients.github_client import GitHubClient
from devopspilot.clients.health_client import HealthClient
from devopspilot.config import GitHubConfig
from devopspilot.exceptions import DockerError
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
from devopspilot.models.readiness import (
    CheckResult,
    CheckStatus,
    DeploymentTargetConfig,
    HealthTargetConfig,
)
from devopspilot.services.docker_service import summarize_container_inspection
from devopspilot.services.log_service import (
    analyze_log_payload,
    sanitize_untrusted_text,
)
from devopspilot.services.readiness_service import (
    collect_docker_container_evidence,
    collect_github_pipeline_evidence,
    collect_http_health_evidence,
    evaluate_readiness_policy,
)


def _normalize_utc_ts(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    normalized = value.strip()
    if normalized.startswith("0001-01-01"):
        return None
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"
    if "." in normalized:
        head, tail = normalized.split(".", 1)
        tz_part = ""
        frac_part = tail
        for sep in ("+", "-"):
            if sep in tail:
                frac_part, rest = tail.split(sep, 1)
                tz_part = f"{sep}{rest}"
                break
        if len(frac_part) > 6:
            frac_part = frac_part[:6]
        normalized = f"{head}.{frac_part}{tz_part}"
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat()


def collect_target_container_logs(
    target: DeploymentTargetConfig,
    *,
    tail: int = DEFAULT_LOG_TAIL,
    lookback_minutes: int = DEFAULT_LOG_LOOKBACK_MINUTES,
    docker_client: DockerClient | None = None,
    now: datetime | None = None,
) -> dict[str, LogAnalysisResult]:
    """Collect and sanitize bounded logs for each required container of a target."""

    collected_at = (now or datetime.now(UTC)).astimezone(UTC).isoformat()
    results: dict[str, LogAnalysisResult] = {}

    owns_client = docker_client is None
    try:
        client = docker_client if docker_client is not None else DockerClient()
    except DockerError as error:
        for container_name in target.required_containers:
            results[container_name] = LogAnalysisResult(
                container=container_name,
                lines_analyzed=0,
                bytes_collected=0,
                truncated=False,
                incomplete=True,
                redaction_count=0,
                findings=(),
                undated_finding_count=0,
                collected_at=collected_at,
                collection_error=error.public_message,
            )
        return results

    try:
        for container_name in target.required_containers:
            try:
                raw_payload = client.get_container_logs(
                    container_name,
                    tail=tail,
                    lookback_minutes=lookback_minutes,
                )
                results[container_name] = analyze_log_payload(
                    raw_payload,
                    collected_at=collected_at,
                )
            except DockerError as error:
                results[container_name] = LogAnalysisResult(
                    container=container_name,
                    lines_analyzed=0,
                    bytes_collected=0,
                    truncated=False,
                    incomplete=True,
                    redaction_count=0,
                    findings=(),
                    undated_finding_count=0,
                    collected_at=collected_at,
                    collection_error=error.public_message,
                )
    finally:
        if owns_client:
            client.close()

    return results


def _collect_container_runtime_details(
    target: DeploymentTargetConfig,
    docker_client: DockerClient | None,
) -> dict[str, dict[str, Any]]:
    details: dict[str, dict[str, Any]] = {}
    owns_client = docker_client is None
    try:
        client = docker_client if docker_client is not None else DockerClient()
    except DockerError:
        return details

    try:
        for name in target.required_containers:
            try:
                attrs = client.inspect_container(name)
                summary = summarize_container_inspection(attrs)
                details[name] = {
                    "oom_killed": summary.get("oom_killed"),
                    "exit_code": summary.get("exit_code"),
                    "restart_count": summary.get("restart_count"),
                    "restarting": summary.get("restarting"),
                    "dead": summary.get("dead"),
                    "paused": summary.get("paused"),
                    "running": summary.get("running"),
                    "status": summary.get("status"),
                    "health_status": summary.get("health_status"),
                    "started_at": summary.get("started_at"),
                    "finished_at": summary.get("finished_at"),
                }
            except DockerError:
                continue
    finally:
        if owns_client:
            client.close()
    return details


def collect_incident_evidence(
    target: DeploymentTargetConfig,
    health_target: HealthTargetConfig,
    *,
    run_id: int | None = None,
    tail: int = DEFAULT_LOG_TAIL,
    lookback_minutes: int = DEFAULT_LOG_LOOKBACK_MINUTES,
    now: datetime | None = None,
    github_config: GitHubConfig | None = None,
    github_client: GitHubClient | None = None,
    docker_client: DockerClient | None = None,
    health_client: HealthClient | None = None,
) -> dict[str, Any]:
    """Collect GitHub, Docker, log, HTTP, and readiness evidence for a target."""

    eval_now = (now or datetime.now(UTC)).astimezone(UTC)
    eval_ts = eval_now.isoformat()

    github_check = collect_github_pipeline_evidence(
        target,
        run_id=run_id,
        now=eval_now,
        github_config=github_config,
        client=github_client,
    )
    docker_check, artifact_identity = collect_docker_container_evidence(
        target,
        now=eval_now,
        client=docker_client,
        health_target=health_target,
    )
    runtime_details = _collect_container_runtime_details(target, docker_client)
    log_analyses = collect_target_container_logs(
        target,
        tail=tail,
        lookback_minutes=lookback_minutes,
        docker_client=docker_client,
        now=eval_now,
    )
    http_check = collect_http_health_evidence(
        health_target,
        client=health_client,
    )
    readiness = evaluate_readiness_policy(
        target,
        checks={
            "github_pipeline": github_check,
            "docker_containers": docker_check,
            "application_http_health": http_check,
        },
        artifact_identity=artifact_identity,
        evaluation_timestamp=eval_ts,
    )

    records: list[EvidenceRecord] = [
        EvidenceRecord(
            evidence_id="ev-github-pipeline",
            source="github_api",
            status=(
                "AVAILABLE" if github_check.status != CheckStatus.UNKNOWN else "PARTIAL"
            ),
            observation_type="confirmed_fact",
            timestamp=_normalize_utc_ts(github_check.evidence_timestamp),
            collected_at=github_check.checked_at,
            summary=github_check.reason,
            details={
                "check_status": github_check.status.value,
                **github_check.evidence,
            },
        ),
        EvidenceRecord(
            evidence_id="ev-docker-containers",
            source="docker_engine",
            status=(
                "AVAILABLE" if docker_check.status != CheckStatus.UNKNOWN else "PARTIAL"
            ),
            observation_type="confirmed_fact",
            timestamp=_normalize_utc_ts(docker_check.evidence_timestamp),
            collected_at=docker_check.checked_at,
            summary=docker_check.reason,
            details={
                "check_status": docker_check.status.value,
                "runtime_details": runtime_details,
                **docker_check.evidence,
            },
        ),
        EvidenceRecord(
            evidence_id="ev-http-health",
            source="http_health_check",
            status=(
                "AVAILABLE"
                if http_check.status != CheckStatus.UNKNOWN
                else "UNAVAILABLE"
            ),
            observation_type="confirmed_fact",
            timestamp=_normalize_utc_ts(http_check.evidence_timestamp),
            collected_at=http_check.checked_at,
            summary=http_check.reason,
            details={"check_status": http_check.status.value, **http_check.evidence},
        ),
    ]

    for name, log_res in log_analyses.items():
        records.append(
            EvidenceRecord(
                evidence_id=f"ev-logs-{name}",
                source="docker_logs",
                status=(
                    "UNAVAILABLE"
                    if log_res.collection_error
                    else (
                        "PARTIAL"
                        if log_res.incomplete or log_res.truncated
                        else "AVAILABLE"
                    )
                ),
                observation_type=(
                    "error" if log_res.collection_error else "confirmed_fact"
                ),
                timestamp=None,
                collected_at=log_res.collected_at,
                summary=(
                    log_res.collection_error
                    or f"Analyzed {log_res.lines_analyzed} log lines ({len(log_res.findings)} error categories)."
                ),
                details=log_res.to_dict(),
            )
        )

    return {
        "evaluation_timestamp": eval_ts,
        "github_check": github_check,
        "docker_check": docker_check,
        "http_check": http_check,
        "readiness": readiness,
        "runtime_details": runtime_details,
        "log_analyses": log_analyses,
        "evidence_records": tuple(records),
    }


def build_incident_timeline(
    collected: dict[str, Any],
) -> tuple[tuple[TimelineEvent, ...], tuple[str, ...]]:
    """Construct a UTC-normalized chronological timeline from collected evidence."""

    events: list[TimelineEvent] = []
    undated: list[str] = []

    github_check: CheckResult = collected["github_check"]
    run_info = github_check.evidence.get("run")
    if isinstance(run_info, dict):
        created_ts = _normalize_utc_ts(run_info.get("created_at"))
        updated_ts = _normalize_utc_ts(run_info.get("updated_at"))
        if created_ts:
            events.append(
                TimelineEvent(
                    timestamp=created_ts,
                    source="github_api",
                    event_type="workflow_run_created",
                    description=(
                        f"Workflow '{run_info.get('name')}' run #{run_info.get('id')} "
                        f"created on branch '{run_info.get('branch')}'."
                    ),
                    timestamp_kind="historical_event",
                    evidence_id="ev-github-pipeline",
                )
            )
        if updated_ts:
            events.append(
                TimelineEvent(
                    timestamp=updated_ts,
                    source="github_api",
                    event_type="workflow_run_updated",
                    description=(
                        f"Workflow run #{run_info.get('id')} status='{run_info.get('status')}', "
                        f"conclusion='{run_info.get('conclusion')}'."
                    ),
                    timestamp_kind="historical_event",
                    evidence_id="ev-github-pipeline",
                )
            )
        if not created_ts and not updated_ts:
            undated.append("GitHub workflow run lacked valid timestamps.")

    runtime_details: dict[str, dict[str, Any]] = collected.get("runtime_details", {})
    for cname, details in runtime_details.items():
        started_ts = _normalize_utc_ts(details.get("started_at"))
        finished_ts = _normalize_utc_ts(details.get("finished_at"))
        if started_ts:
            events.append(
                TimelineEvent(
                    timestamp=started_ts,
                    source="docker_engine",
                    event_type="container_started",
                    description=f"Container '{cname}' started (status={details.get('status')}).",
                    timestamp_kind="historical_event",
                    evidence_id="ev-docker-containers",
                )
            )
        if finished_ts and details.get("running") is False:
            events.append(
                TimelineEvent(
                    timestamp=finished_ts,
                    source="docker_engine",
                    event_type="container_finished",
                    description=(
                        f"Container '{cname}' stopped with exit_code={details.get('exit_code')} "
                        f"(oom_killed={details.get('oom_killed')})."
                    ),
                    timestamp_kind="historical_event",
                    evidence_id="ev-docker-containers",
                )
            )

    log_analyses: dict[str, LogAnalysisResult] = collected.get("log_analyses", {})
    for cname, log_res in log_analyses.items():
        for finding in log_res.findings:
            for ts in finding.timestamps:
                norm_ts = _normalize_utc_ts(ts)
                if norm_ts:
                    events.append(
                        TimelineEvent(
                            timestamp=norm_ts,
                            source="docker_logs",
                            event_type=f"log_{finding.category}",
                            description=(
                                f"Container '{cname}' logged '{finding.category}' "
                                f"({finding.occurrence_count} total occurrences)."
                            ),
                            timestamp_kind="historical_event",
                            evidence_id=f"ev-logs-{cname}",
                        )
                    )
            if finding.has_undated_matches:
                undated.append(
                    f"Container '{cname}' has undated '{finding.category}' log entries."
                )

    http_check: CheckResult = collected["http_check"]
    http_ts = _normalize_utc_ts(http_check.checked_at)
    if http_ts:
        events.append(
            TimelineEvent(
                timestamp=http_ts,
                source="http_health_check",
                event_type="http_health_probe",
                description=f"HTTP health probe observed {http_check.status.value}: {http_check.reason}",
                timestamp_kind="observation_time",
                evidence_id="ev-http-health",
            )
        )

    eval_ts = _normalize_utc_ts(collected["evaluation_timestamp"])
    if eval_ts:
        events.append(
            TimelineEvent(
                timestamp=eval_ts,
                source="incident_detective",
                event_type="incident_evaluation",
                description="Incident investigation evaluated collected evidence.",
                timestamp_kind="observation_time",
                evidence_id="ev-docker-containers",
            )
        )

    events.sort(key=lambda item: item.timestamp)
    return tuple(events), tuple(undated)


def evaluate_incident(
    target: DeploymentTargetConfig,
    collected: dict[str, Any],
    *,
    symptom: str | None = None,
    confirmed_critical_impact: bool = False,
) -> IncidentReport:
    """Deterministically classify incident severity, status, hypotheses, and recommendations."""

    eval_ts: str = collected["evaluation_timestamp"]
    github_check: CheckResult = collected["github_check"]
    docker_check: CheckResult = collected["docker_check"]
    http_check: CheckResult = collected["http_check"]
    runtime_details: dict[str, dict[str, Any]] = collected.get("runtime_details", {})
    log_analyses: dict[str, LogAnalysisResult] = collected.get("log_analyses", {})
    evidence_records: tuple[EvidenceRecord, ...] = collected["evidence_records"]

    sanitized_symptom = sanitize_untrusted_text(symptom)
    observed_symptoms: list[str] = []
    if sanitized_symptom:
        observed_symptoms.append(
            f"Reported symptom (untrusted input): {sanitized_symptom}"
        )
    if docker_check.status != CheckStatus.PASS:
        observed_symptoms.append(
            f"Docker container check {docker_check.status.value}: {docker_check.reason}"
        )
    if http_check.status != CheckStatus.PASS:
        observed_symptoms.append(
            f"HTTP health check {http_check.status.value}: {http_check.reason}"
        )
    if github_check.status != CheckStatus.PASS:
        observed_symptoms.append(
            f"GitHub pipeline check {github_check.status.value}: {github_check.reason}"
        )

    # Gather log categories across target containers
    log_categories: dict[str, int] = {}
    log_evidence_ids: list[str] = []
    missing_or_contradictory: list[str] = []
    for cname, log_res in log_analyses.items():
        if log_res.collection_error:
            missing_or_contradictory.append(
                f"Logs unavailable for '{cname}': {log_res.collection_error}"
            )
        elif log_res.truncated or log_res.incomplete:
            missing_or_contradictory.append(
                f"Logs for '{cname}' were truncated or incomplete (bytes={log_res.bytes_collected})."
            )
        if log_res.findings:
            log_evidence_ids.append(f"ev-logs-{cname}")
        for finding in log_res.findings:
            log_categories[finding.category] = (
                log_categories.get(finding.category, 0) + finding.occurrence_count
            )

    if github_check.status == CheckStatus.UNKNOWN:
        missing_or_contradictory.append(
            f"GitHub pipeline evidence: {github_check.reason}"
        )
    if docker_check.status == CheckStatus.UNKNOWN:
        missing_or_contradictory.append(
            f"Docker container evidence: {docker_check.reason}"
        )
    if http_check.status == CheckStatus.UNKNOWN:
        missing_or_contradictory.append(f"HTTP health evidence: {http_check.reason}")

    any_oom = any(d.get("oom_killed") is True for d in runtime_details.values())
    any_sigkill_137 = any(
        d.get("exit_code") == 137 and d.get("oom_killed") is not True
        for d in runtime_details.values()
    )
    any_restarting = any(
        d.get("restarting") is True
        or (isinstance(d.get("restart_count"), int) and d.get("restart_count", 0) >= 2)
        for d in runtime_details.values()
    )

    hypotheses: list[RootCauseHypothesis] = []
    recommendations: list[RecoveryRecommendation] = []

    # 1. OOMKilled confirmed
    if any_oom:
        hypotheses.append(
            RootCauseHypothesis(
                hypothesis_id="hyp-oom-killed",
                cause_category="out_of_memory_termination",
                explanation=(
                    "Docker Engine reports OOMKilled=true on a target container, providing "
                    "strong evidence of an out-of-memory kernel termination."
                ),
                confidence=HypothesisConfidence.HIGH,
                supporting_evidence_ids=("ev-docker-containers", *log_evidence_ids),
                additional_evidence_needed=(
                    "Container memory limit configuration and pre-termination memory usage trends.",
                ),
                recommended_steps=(
                    "Inspect container memory limits and recent memory usage with `get_docker_container_stats`.",
                    "Review application memory allocation patterns before approving a memory limit increase.",
                ),
            )
        )

    # 2. Exit code 137 without OOMKilled=true
    if any_sigkill_137:
        hypotheses.append(
            RootCauseHypothesis(
                hypothesis_id="hyp-sigkill-137",
                cause_category="sigkill_termination",
                explanation=(
                    "Target container exited with code 137 (SIGKILL) without OOMKilled=true; "
                    "this indicates forced termination or memory pressure, not confirmed OOM."
                ),
                confidence=HypothesisConfidence.MEDIUM,
                supporting_evidence_ids=("ev-docker-containers", *log_evidence_ids),
                contradictory_evidence=("Docker Engine did not set OOMKilled=true.",),
                additional_evidence_needed=(
                    "Host kernel dmesg/OOM logs or operator stop/kill audit history.",
                ),
                recommended_steps=(
                    "Check whether an operator or orchestrator sent SIGKILL or if host memory pressure occurred.",
                ),
            )
        )

    # 3. Crash loop / restarting
    if any_restarting and (
        "application_exception" in log_categories
        or "restart_crash_indicator" in log_categories
    ):
        hypotheses.append(
            RootCauseHypothesis(
                hypothesis_id="hyp-crash-loop",
                cause_category="container_crash_loop",
                explanation=(
                    "Target container shows repeated restarts or restarting state alongside "
                    "application exception or crash indicators in logs."
                ),
                confidence=HypothesisConfidence.HIGH,
                supporting_evidence_ids=("ev-docker-containers", *log_evidence_ids),
                additional_evidence_needed=(
                    "Startup configuration and dependency health.",
                ),
                recommended_steps=(
                    "Inspect sanitized log findings with `analyze_container_logs` for startup exceptions.",
                ),
            )
        )

    # 4. Database dependency failure
    if "database_connection_failure" in log_categories and (
        docker_check.status == CheckStatus.FAIL or http_check.status != CheckStatus.PASS
    ):
        hypotheses.append(
            RootCauseHypothesis(
                hypothesis_id="hyp-db-dependency",
                cause_category="database_dependency_failure",
                explanation=(
                    "Target container logs contain database connection failure signatures "
                    "while runtime container or HTTP health checks are failing."
                ),
                confidence=HypothesisConfidence.MEDIUM,
                supporting_evidence_ids=(
                    "ev-docker-containers",
                    "ev-http-health",
                    *log_evidence_ids,
                ),
                additional_evidence_needed=(
                    "Database server reachability and connection pool status.",
                ),
                recommended_steps=(
                    "Verify database service availability and credentials configuration without exposing secrets.",
                ),
            )
        )

    # 5. Specific log signatures (port conflict, permission, missing config, DNS)
    if "address_already_in_use" in log_categories:
        hypotheses.append(
            RootCauseHypothesis(
                hypothesis_id="hyp-port-conflict",
                cause_category="port_binding_conflict",
                explanation="Container logs indicate an address/port binding conflict (EADDRINUSE).",
                confidence=HypothesisConfidence.MEDIUM,
                supporting_evidence_ids=tuple(log_evidence_ids),
                recommended_steps=(
                    "Verify host and container port mappings before restarting.",
                ),
            )
        )
    if "missing_configuration" in log_categories:
        hypotheses.append(
            RootCauseHypothesis(
                hypothesis_id="hyp-missing-config",
                cause_category="missing_configuration",
                explanation="Container logs report missing configuration files or required environment settings.",
                confidence=HypothesisConfidence.MEDIUM,
                supporting_evidence_ids=tuple(log_evidence_ids),
                recommended_steps=(
                    "Review non-secret deployment configuration keys for the target.",
                ),
            )
        )

    # 6. HTTP failure with healthy container
    if (
        http_check.status != CheckStatus.PASS
        and docker_check.status == CheckStatus.PASS
    ):
        hypotheses.append(
            RootCauseHypothesis(
                hypothesis_id="hyp-http-routing-or-dep",
                cause_category="application_routing_or_dependency_failure",
                explanation=(
                    "Target container is running and healthy in Docker, but the HTTP health "
                    "endpoint check did not pass; investigate routing, endpoint path, or downstream dependencies."
                ),
                confidence=HypothesisConfidence.MEDIUM,
                supporting_evidence_ids=("ev-docker-containers", "ev-http-health"),
                contradictory_evidence=(
                    "Docker container health check reports HEALTHY.",
                ),
                additional_evidence_needed=(
                    "Reverse proxy or application health handler logs.",
                ),
                recommended_steps=(
                    "Verify the configured health endpoint path and port mapping with `get_deployment_requirements`.",
                ),
            )
        )

    # 7. Failed GitHub pipeline with healthy running application
    if (
        github_check.status == CheckStatus.FAIL
        and docker_check.status == CheckStatus.PASS
        and http_check.status == CheckStatus.PASS
    ):
        hypotheses.append(
            RootCauseHypothesis(
                hypothesis_id="hyp-cicd-only",
                cause_category="ci_cd_failure_without_runtime_impact",
                explanation=(
                    "GitHub Actions pipeline failed, while the currently running container and "
                    "HTTP health endpoint are passing. CI/CD failure has no established runtime impact."
                ),
                confidence=HypothesisConfidence.HIGH,
                supporting_evidence_ids=(
                    "ev-github-pipeline",
                    "ev-docker-containers",
                    "ev-http-health",
                ),
                recommended_steps=(
                    "Investigate failed CI/CD jobs with `analyze_github_pipeline` before promoting new builds.",
                ),
            )
        )

    # Determine status and deterministic impact-based severity.
    # Technical failures alone (including OOMKilled=true or single-target outage)
    # produce HIGH unless explicit critical/widespread service impact is confirmed.
    if confirmed_critical_impact and (
        docker_check.status == CheckStatus.FAIL or http_check.status == CheckStatus.FAIL
    ):
        incident_status = IncidentStatus.ACTIVE_INCIDENT
        severity = IncidentSeverity.CRITICAL
        severity_rationale = "Confirmed active outage with explicit critical or widespread service impact."
    elif any_oom or (
        docker_check.status == CheckStatus.FAIL
        and http_check.status == CheckStatus.FAIL
    ):
        incident_status = IncidentStatus.ACTIVE_INCIDENT
        severity = IncidentSeverity.HIGH
        severity_rationale = (
            "Confirmed target application outage (OOMKilled=true); "
            "not elevated to CRITICAL without explicit widespread/business impact evidence."
            if any_oom
            else "Confirmed target application outage (Docker container and HTTP health failing); "
            "not elevated to CRITICAL without explicit widespread/business impact evidence."
        )
    elif (
        docker_check.status == CheckStatus.FAIL or http_check.status == CheckStatus.FAIL
    ):
        incident_status = IncidentStatus.ACTIVE_INCIDENT
        severity = IncidentSeverity.HIGH
        severity_rationale = "Confirmed runtime failure in target Docker container or HTTP health endpoint."
    elif (
        http_check.status == CheckStatus.UNKNOWN
        and docker_check.status == CheckStatus.PASS
    ):
        incident_status = IncidentStatus.DEGRADED
        severity = IncidentSeverity.MEDIUM
        severity_rationale = "Target container is healthy, but HTTP health endpoint is unreachable or timed out."
    elif (
        docker_check.status == CheckStatus.UNKNOWN
        and http_check.status == CheckStatus.UNKNOWN
    ):
        incident_status = IncidentStatus.INCONCLUSIVE
        severity = IncidentSeverity.UNKNOWN
        severity_rationale = "Both Docker container and HTTP health evidence are unavailable or inconclusive."
    elif (
        github_check.status == CheckStatus.FAIL
        and docker_check.status == CheckStatus.PASS
        and http_check.status == CheckStatus.PASS
    ):
        incident_status = IncidentStatus.CI_CD_FAILURE_ONLY
        severity = IncidentSeverity.LOW
        severity_rationale = (
            "CI/CD pipeline failed, but running container and HTTP health checks pass "
            "with no established runtime impact."
        )
    elif log_categories:
        incident_status = IncidentStatus.DEGRADED
        severity = IncidentSeverity.MEDIUM
        severity_rationale = "Runtime checks pass, but sanitized container logs contain error signatures requiring review."
    else:
        incident_status = IncidentStatus.NO_ACTIVE_INCIDENT
        severity = IncidentSeverity.LOW
        severity_rationale = "All available runtime checks pass and no error signatures were detected in bounded logs."

    if not hypotheses:
        if incident_status == IncidentStatus.NO_ACTIVE_INCIDENT:
            hypotheses.append(
                RootCauseHypothesis(
                    hypothesis_id="hyp-no-incident",
                    cause_category="no_active_incident",
                    explanation="No active incident detected within the observed target scope.",
                    confidence=HypothesisConfidence.HIGH,
                    supporting_evidence_ids=("ev-docker-containers", "ev-http-health"),
                )
            )
        else:
            hypotheses.append(
                RootCauseHypothesis(
                    hypothesis_id="hyp-inconclusive",
                    cause_category="inconclusive_evidence",
                    explanation=(
                        "Available evidence is insufficient or incomplete to establish a specific root cause."
                    ),
                    confidence=HypothesisConfidence.LOW,
                    supporting_evidence_ids=tuple(
                        r.evidence_id for r in evidence_records
                    ),
                    additional_evidence_needed=(
                        "Complete Docker Engine inspection, fresh GitHub run, or reachable HTTP endpoint.",
                    ),
                    recommended_steps=(
                        "Verify Docker Engine connectivity and target container availability.",
                    ),
                )
            )

    # Prioritized non-destructive recommendations
    priority = 1
    for hyp in hypotheses:
        for step in hyp.recommended_steps:
            recommendations.append(
                RecoveryRecommendation(
                    priority=priority,
                    action=step,
                    rationale=f"Supports hypothesis '{hyp.cause_category}' ({hyp.confidence.value} confidence).",
                    requires_human_approval=True,
                    destructive=False,
                )
            )
            priority += 1

    if not recommendations:
        recommendations.append(
            RecoveryRecommendation(
                priority=1,
                action="Continue passive monitoring; no corrective action required.",
                rationale="All observed target checks are healthy.",
                requires_human_approval=False,
                destructive=False,
            )
        )

    timeline, undated = build_incident_timeline(collected)
    available_sources = sum(1 for r in evidence_records if r.status == "AVAILABLE")
    completeness = {
        "total_sources": len(evidence_records),
        "available_sources": available_sources,
        "partial_or_unavailable_sources": len(evidence_records) - available_sources,
        "is_complete": available_sources == len(evidence_records),
    }

    return IncidentReport(
        investigation_id=f"inc-{uuid4().hex[:12]}",
        target=target.name,
        application=target.application,
        environment=target.environment,
        evaluation_timestamp=eval_ts,
        incident_status=incident_status,
        severity=severity,
        severity_rationale=severity_rationale,
        evidence_completeness=completeness,
        observed_symptoms=tuple(observed_symptoms),
        evidence_records=evidence_records,
        timeline=timeline,
        undated_observations=undated,
        hypotheses=tuple(hypotheses),
        contradictory_or_missing_evidence=tuple(missing_or_contradictory),
        recommendations=tuple(recommendations),
        automatic_recovery=False,
    )

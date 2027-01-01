from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import httpx

from devopspilot.clients.docker_client import DockerClient
from devopspilot.clients.github_client import GitHubClient
from devopspilot.clients.health_client import HealthClient
from devopspilot.config import GitHubConfig
from devopspilot.models.incident import (
    HypothesisConfidence,
    IncidentSeverity,
    IncidentStatus,
)
from devopspilot.models.readiness import (
    DeploymentTargetConfig,
    FreshnessPolicy,
    HealthTargetConfig,
)
from devopspilot.services.incident_service import (
    collect_incident_evidence,
    evaluate_incident,
)


def _target() -> DeploymentTargetConfig:
    return DeploymentTargetConfig(
        name="app-dev",
        application="app",
        environment="development",
        github_owner="Hacker3S",
        github_repo="devopspilot",
        github_workflow="Demo CI",
        github_branch="main",
        required_containers=("app-c1",),
        health_target="local-app",
        freshness_policy=FreshnessPolicy(max_age_seconds=86400),
    )


def _health_target() -> HealthTargetConfig:
    return HealthTargetConfig(name="local-app", url="http://127.0.0.1:8080/health")


def _gh_client(
    now: datetime, *, conclusion: str = "success", status_code: int = 200
) -> GitHubClient:
    cfg = GitHubConfig(
        token="ghp_testtoken123456", owner="Hacker3S", repo="devopspilot"
    )
    ts = (now - timedelta(minutes=5)).isoformat()

    def handler(request: httpx.Request) -> httpx.Response:
        if status_code != 200:
            return httpx.Response(status_code, json={"message": "Error"})
        p = request.url.path
        if p.endswith("/actions/workflows"):
            return httpx.Response(
                200,
                json={
                    "total_count": 1,
                    "workflows": [
                        {
                            "id": 1,
                            "name": "Demo CI",
                            "path": ".github/workflows/demo.yml",
                        }
                    ],
                },
            )
        if p.endswith("/actions/runs"):
            return httpx.Response(
                200,
                json={
                    "total_count": 1,
                    "workflow_runs": [
                        {
                            "id": 100,
                            "name": "Demo CI",
                            "workflow_id": 1,
                            "status": "completed",
                            "conclusion": conclusion,
                            "head_branch": "main",
                            "head_sha": "abc1234",
                            "created_at": ts,
                            "updated_at": ts,
                        }
                    ],
                },
            )
        if p.endswith("/actions/runs/100/jobs"):
            job_conc = "success" if conclusion == "success" else "failure"
            return httpx.Response(
                200,
                json={
                    "total_count": 1,
                    "jobs": [
                        {
                            "id": 1,
                            "name": "test",
                            "status": "completed",
                            "conclusion": job_conc,
                            "steps": [],
                        }
                    ],
                },
            )
        return httpx.Response(404)

    return GitHubClient(cfg, transport=httpx.MockTransport(handler))


def _docker_client(attrs: dict, logs_bytes: bytes = b"") -> DockerClient:
    c = MagicMock()
    c.attrs = attrs
    c.logs.return_value = logs_bytes
    sdk = MagicMock()
    sdk.containers.get.return_value = c
    return DockerClient(client=sdk)


def _raise_connect_error(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("down", request=request)


def test_oom_killed_vs_exit_code_137():
    now = datetime(2027, 1, 1, 12, 0, 0, tzinfo=UTC)
    oom_attrs = {
        "Id": "aaa111222333",
        "Name": "/app-c1",
        "Config": {"Image": "app:1"},
        "State": {
            "Status": "exited",
            "Running": False,
            "OOMKilled": True,
            "ExitCode": 137,
            "StartedAt": "2027-01-01T11:50:00Z",
            "FinishedAt": "2027-01-01T11:55:00Z",
        },
    }
    collected = collect_incident_evidence(
        _target(),
        _health_target(),
        now=now,
        github_client=_gh_client(now),
        docker_client=_docker_client(
            oom_attrs, b"2027-01-01T11:54:59Z Out of memory\n"
        ),
        health_client=HealthClient(transport=httpx.MockTransport(_raise_connect_error)),
    )
    report = evaluate_incident(_target(), collected)
    assert report.severity == IncidentSeverity.HIGH
    assert "not elevated to CRITICAL" in report.severity_rationale
    assert report.incident_status == IncidentStatus.ACTIVE_INCIDENT
    assert report.hypotheses[0].cause_category == "out_of_memory_termination"
    assert report.hypotheses[0].confidence == HypothesisConfidence.HIGH
    assert report.automatic_recovery is False

    # CRITICAL only with explicit critical/widespread service impact evidence
    report_critical = evaluate_incident(
        _target(), collected, confirmed_critical_impact=True
    )
    assert report_critical.severity == IncidentSeverity.CRITICAL

    # Exit code 137 WITHOUT OOMKilled=true -> NOT confirmed OOM
    sigkill_attrs = {
        **oom_attrs,
        "State": {**oom_attrs["State"], "OOMKilled": False, "ExitCode": 137},
    }
    collected_137 = collect_incident_evidence(
        _target(),
        _health_target(),
        now=now,
        github_client=_gh_client(now),
        docker_client=_docker_client(sigkill_attrs),
        health_client=HealthClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(503))
        ),
    )
    report_137 = evaluate_incident(_target(), collected_137)
    assert report_137.hypotheses[0].cause_category == "sigkill_termination"
    assert report_137.hypotheses[0].confidence == HypothesisConfidence.MEDIUM
    assert "OOMKilled=true" in report_137.hypotheses[0].contradictory_evidence[0]


def test_cicd_failure_without_runtime_impact():
    now = datetime(2027, 1, 1, 12, 0, 0, tzinfo=UTC)
    healthy_attrs = {
        "Id": "aaa111222333",
        "Name": "/app-c1",
        "Config": {"Image": "app:1"},
        "State": {
            "Status": "running",
            "Running": True,
            "Health": {"Status": "healthy"},
            "StartedAt": "2027-01-01T11:00:00Z",
        },
    }
    collected = collect_incident_evidence(
        _target(),
        _health_target(),
        now=now,
        github_client=_gh_client(now, conclusion="failure"),
        docker_client=_docker_client(healthy_attrs),
        health_client=HealthClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(200))
        ),
    )
    report = evaluate_incident(_target(), collected)
    assert report.incident_status == IncidentStatus.CI_CD_FAILURE_ONLY
    assert report.severity == IncidentSeverity.LOW
    assert report.hypotheses[0].cause_category == "ci_cd_failure_without_runtime_impact"


def test_database_failure_and_crash_loop_and_healthy():
    now = datetime(2027, 1, 1, 12, 0, 0, tzinfo=UTC)
    restarting_attrs = {
        "Id": "aaa111222333",
        "Name": "/app-c1",
        "RestartCount": 4,
        "Config": {"Image": "app:1"},
        "State": {
            "Status": "restarting",
            "Running": True,
            "Restarting": True,
            "Health": {"Status": "unhealthy"},
            "StartedAt": "2027-01-01T11:00:00Z",
        },
    }
    logs = (
        b"2027-01-01T11:58:00Z Traceback (most recent call last)\n"
        b"2027-01-01T11:58:01Z OperationalError: could not connect to server\n"
    )
    collected = collect_incident_evidence(
        _target(),
        _health_target(),
        now=now,
        github_client=_gh_client(now),
        docker_client=_docker_client(restarting_attrs, logs),
        health_client=HealthClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(503))
        ),
    )
    report = evaluate_incident(_target(), collected)
    cats = {h.cause_category for h in report.hypotheses}
    assert "container_crash_loop" in cats
    assert "database_dependency_failure" in cats
    assert report.severity == IncidentSeverity.HIGH

    # Healthy system -> NO_ACTIVE_INCIDENT
    healthy_attrs = {
        "Id": "aaa111222333",
        "Name": "/app-c1",
        "Config": {"Image": "app:1"},
        "State": {
            "Status": "running",
            "Running": True,
            "Health": {"Status": "healthy"},
            "StartedAt": "2027-01-01T11:00:00Z",
        },
    }
    collected_ok = collect_incident_evidence(
        _target(),
        _health_target(),
        now=now,
        github_client=_gh_client(now),
        docker_client=_docker_client(
            healthy_attrs, b"2027-01-01T11:59:00Z GET /health 200\n"
        ),
        health_client=HealthClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(200))
        ),
    )
    report_ok = evaluate_incident(_target(), collected_ok)
    assert report_ok.incident_status == IncidentStatus.NO_ACTIVE_INCIDENT
    assert report_ok.severity == IncidentSeverity.LOW
    assert report_ok.hypotheses[0].cause_category == "no_active_incident"


def test_partial_evidence_and_timeline_ordering():
    now = datetime(2027, 1, 1, 12, 0, 0, tzinfo=UTC)
    healthy_attrs = {
        "Id": "aaa111222333",
        "Name": "/app-c1",
        "Config": {"Image": "app:1"},
        "State": {
            "Status": "running",
            "Running": True,
            "Health": {"Status": "healthy"},
            "StartedAt": "2027-01-01T11:00:00Z",
        },
    }
    # GitHub returns 500 -> partial evidence, Docker + HTTP still succeed
    collected = collect_incident_evidence(
        _target(),
        _health_target(),
        now=now,
        github_client=_gh_client(now, status_code=500),
        docker_client=_docker_client(healthy_attrs, b"undated ERROR: timeout\n"),
        health_client=HealthClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(200))
        ),
    )
    report = evaluate_incident(_target(), collected)
    assert report.evidence_completeness["is_complete"] is False
    timestamps = [e.timestamp for e in report.timeline]
    assert timestamps == sorted(timestamps)
    assert any("undated" in item.lower() for item in report.undated_observations)
    http_events = [e for e in report.timeline if e.event_type == "http_health_probe"]
    assert http_events[0].timestamp_kind == "observation_time"

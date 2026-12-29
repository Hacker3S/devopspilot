from datetime import UTC, datetime, timedelta
from itertools import product
from unittest.mock import MagicMock, patch

import httpx
import pytest
from docker.errors import NotFound

from devopspilot.clients.docker_client import DockerClient
from devopspilot.clients.github_client import GitHubClient
from devopspilot.clients.health_client import HealthClient
from devopspilot.config import (
    GitHubConfig,
    load_deployment_targets,
    load_health_targets,
)
from devopspilot.exceptions import ConfigurationError
from devopspilot.models.readiness import (
    ArtifactVerificationStatus,
    CheckResult,
    CheckStatus,
    DeploymentTargetConfig,
    FreshnessPolicy,
    HealthTargetConfig,
    ReadinessDecision,
)
from devopspilot.prompts.diagnostic_prompts import assess_deployment_readiness
from devopspilot.server import mcp
from devopspilot.services.readiness_service import (
    collect_docker_container_evidence,
    collect_github_pipeline_evidence,
    collect_http_health_evidence,
    evaluate_readiness_policy,
)
from devopspilot.tools.readiness_tools import (
    evaluate_deployment_readiness,
    get_deployment_requirements,
)


def _sample_target(**overrides) -> DeploymentTargetConfig:
    defaults = {
        "name": "devopspilot-local",
        "application": "devopspilot",
        "environment": "development",
        "github_owner": "Hacker3S",
        "github_repo": "devopspilot",
        "github_workflow": "Demo CI",
        "github_branch": "main",
        "required_containers": ("devopspilot-healthy",),
        "health_target": "local-app",
        "freshness_policy": FreshnessPolicy(max_age_seconds=3600),
    }
    defaults.update(overrides)
    return DeploymentTargetConfig(**defaults)


def _sample_github_config() -> GitHubConfig:
    return GitHubConfig(
        token="ghp_testtoken123456789",
        owner="Hacker3S",
        repo="devopspilot",
    )


def _make_check(name: str, status: CheckStatus) -> CheckResult:
    return CheckResult(
        name=name,
        status=status,
        reason=f"{name} is {status.value}",
        checked_at="2026-12-29T12:00:00+00:00",
    )


@pytest.mark.parametrize(
    ("gh_status", "docker_status", "http_status"),
    list(product(CheckStatus, CheckStatus, CheckStatus)),
)
def test_readiness_policy_all_27_combinations(
    gh_status: CheckStatus,
    docker_status: CheckStatus,
    http_status: CheckStatus,
):
    target = _sample_target()
    result = evaluate_readiness_policy(
        target,
        checks={
            "github_pipeline": _make_check("github_pipeline", gh_status),
            "docker_containers": _make_check("docker_containers", docker_status),
            "application_http_health": _make_check(
                "application_http_health", http_status
            ),
        },
        artifact_identity={"status": "NOT_REQUIRED"},
    )

    statuses = (gh_status, docker_status, http_status)
    if CheckStatus.FAIL in statuses:
        assert result.decision == ReadinessDecision.BLOCKED
        assert result.deployment_ready is False
    elif CheckStatus.UNKNOWN in statuses:
        assert result.decision == ReadinessDecision.UNKNOWN
        assert result.deployment_ready is False
    else:
        assert result.decision == ReadinessDecision.READY
        assert result.deployment_ready is True


def test_readiness_policy_empty_or_incomplete_checks_never_ready():
    target = _sample_target()
    empty_result = evaluate_readiness_policy(
        target,
        checks={},
        artifact_identity={"status": "NOT_REQUIRED"},
    )
    assert empty_result.decision == ReadinessDecision.UNKNOWN
    assert empty_result.deployment_ready is False
    assert len(empty_result.missing_or_inconclusive) == 3

    partial_result = evaluate_readiness_policy(
        target,
        checks={"github_pipeline": _make_check("github_pipeline", CheckStatus.PASS)},
        artifact_identity={"status": "NOT_REQUIRED"},
    )
    assert partial_result.decision == ReadinessDecision.UNKNOWN
    assert partial_result.deployment_ready is False


def test_github_pipeline_evidence_scenarios():
    now = datetime(2026, 12, 29, 12, 0, 0, tzinfo=UTC)
    fresh_ts = (now - timedelta(minutes=10)).isoformat()
    stale_ts = (now - timedelta(hours=5)).isoformat()
    cfg = _sample_github_config()

    def make_gh_client(
        *,
        run_status: str = "completed",
        run_conclusion: str | None = "success",
        branch: str = "main",
        sha: str = "abc1234567890",
        updated_at: str = fresh_ts,
        workflow_name: str = "Demo CI",
        jobs_total: int = 1,
        job_status: str = "completed",
        job_conclusion: str | None = "success",
        workflows: list[dict] | None = None,
    ) -> GitHubClient:
        wf_list = (
            workflows
            if workflows is not None
            else [{"id": 10, "name": "Demo CI", "path": ".github/workflows/demo.yml"}]
        )
        run_obj = {
            "id": 999,
            "name": workflow_name,
            "workflow_id": 10,
            "run_number": 42,
            "status": run_status,
            "conclusion": run_conclusion,
            "head_branch": branch,
            "head_sha": sha,
            "created_at": updated_at,
            "updated_at": updated_at,
            "html_url": "https://github.com/Hacker3S/devopspilot/actions/runs/999",
        }

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/actions/workflows"):
                return httpx.Response(
                    200, json={"total_count": len(wf_list), "workflows": wf_list}
                )
            if path.endswith("/actions/runs"):
                return httpx.Response(
                    200, json={"total_count": 1, "workflow_runs": [run_obj]}
                )
            if path.endswith("/actions/runs/999"):
                return httpx.Response(200, json=run_obj)
            if path.endswith("/actions/runs/999/jobs"):
                return httpx.Response(
                    200,
                    json={
                        "total_count": jobs_total,
                        "jobs": [
                            {
                                "id": 1,
                                "name": "test",
                                "status": job_status,
                                "conclusion": job_conclusion,
                                "steps": [],
                            }
                        ],
                    },
                )
            return httpx.Response(404, json={"message": "Not Found"})

        return GitHubClient(cfg, transport=httpx.MockTransport(handler))

    # 1. Valid fresh success -> PASS
    with make_gh_client() as client:
        res = collect_github_pipeline_evidence(
            _sample_target(), now=now, github_config=cfg, client=client
        )
    assert res.status == CheckStatus.PASS

    # 2. Stale evidence -> UNKNOWN
    with make_gh_client(updated_at=stale_ts) as client:
        res = collect_github_pipeline_evidence(
            _sample_target(), now=now, github_config=cfg, client=client
        )
    assert res.status == CheckStatus.UNKNOWN
    assert "stale" in res.reason.lower()

    # 3. Pending run -> UNKNOWN
    with make_gh_client(run_status="in_progress", run_conclusion=None) as client:
        res = collect_github_pipeline_evidence(
            _sample_target(), now=now, github_config=cfg, client=client
        )
    assert res.status == CheckStatus.UNKNOWN

    # 4. Failed run -> FAIL
    with make_gh_client(run_conclusion="failure") as client:
        res = collect_github_pipeline_evidence(
            _sample_target(), now=now, github_config=cfg, client=client
        )
    assert res.status == CheckStatus.FAIL

    # 5. Incomplete pagination (total_count=2, returned=1) -> UNKNOWN
    with make_gh_client(jobs_total=2) as client:
        res = collect_github_pipeline_evidence(
            _sample_target(), now=now, github_config=cfg, client=client
        )
    assert res.status == CheckStatus.UNKNOWN

    # 6. Wrong branch on explicit run_id -> FAIL
    with make_gh_client(branch="feature/other") as client:
        res = collect_github_pipeline_evidence(
            _sample_target(), run_id=999, now=now, github_config=cfg, client=client
        )
    assert res.status == CheckStatus.FAIL

    # 7. Commit SHA mismatch -> FAIL; match -> PASS
    with make_gh_client(sha="deadbeef123456") as client:
        res = collect_github_pipeline_evidence(
            _sample_target(expected_commit_sha="abc1234"),
            now=now,
            github_config=cfg,
            client=client,
        )
    assert res.status == CheckStatus.FAIL

    with make_gh_client(sha="abc1234567890") as client:
        res = collect_github_pipeline_evidence(
            _sample_target(expected_commit_sha="abc1234"),
            now=now,
            github_config=cfg,
            client=client,
        )
    assert res.status == CheckStatus.PASS

    # 8. Unrelated workflow not silently selected -> UNKNOWN
    with make_gh_client(
        workflows=[
            {"id": 99, "name": "Unrelated", "path": ".github/workflows/other.yml"}
        ]
    ) as client:
        res = collect_github_pipeline_evidence(
            _sample_target(), now=now, github_config=cfg, client=client
        )
    assert res.status == CheckStatus.UNKNOWN


def test_github_errors_handled_conservatively_without_secret_leak():
    cfg = _sample_github_config()

    def auth_fail(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"message": "Bad credentials"})

    with GitHubClient(cfg, transport=httpx.MockTransport(auth_fail)) as client:
        res = collect_github_pipeline_evidence(
            _sample_target(), github_config=cfg, client=client
        )

    assert res.status == CheckStatus.UNKNOWN
    assert "ghp_testtoken123456789" not in str(res.to_dict())


def test_docker_evidence_and_artifact_identity():
    def make_sdk_for_attrs(attrs_map: dict[str, dict]) -> MagicMock:
        sdk = MagicMock()

        def get_container(name: str):
            if name not in attrs_map:
                raise NotFound("missing")
            c = MagicMock()
            c.attrs = attrs_map[name]
            return c

        sdk.containers.get.side_effect = get_container
        return sdk

    healthy_attrs = {
        "Id": "1234567890abcdef",
        "Name": "/devopspilot-healthy",
        "Image": "sha256:aaa111",
        "Config": {"Image": "nginx:alpine"},
        "State": {
            "Status": "running",
            "Running": True,
            "Paused": False,
            "Restarting": False,
            "Dead": False,
            "OOMKilled": False,
            "StartedAt": "2026-12-29T10:00:00Z",
            "Health": {"Status": "healthy"},
        },
    }
    unhealthy_unrelated = {
        "Id": "fedcba0987654321",
        "Name": "/devopspilot-unhealthy",
        "State": {"Status": "exited", "Running": False},
    }

    # Unrelated unhealthy container does NOT affect target readiness
    sdk = make_sdk_for_attrs(
        {
            "devopspilot-healthy": healthy_attrs,
            "devopspilot-unhealthy": unhealthy_unrelated,
        }
    )
    check, art = collect_docker_container_evidence(
        _sample_target(), client=DockerClient(client=sdk)
    )
    assert check.status == CheckStatus.PASS
    assert art["pipeline_proves_running_container"] is False
    assert art["status"] == ArtifactVerificationStatus.NOT_REQUIRED.value

    # Missing required container -> FAIL
    sdk_missing = make_sdk_for_attrs({})
    check_missing, _ = collect_docker_container_evidence(
        _sample_target(), client=DockerClient(client=sdk_missing)
    )
    assert check_missing.status == CheckStatus.FAIL

    # Expected image digest match -> VERIFIED + PASS
    check_match, art_match = collect_docker_container_evidence(
        _sample_target(expected_image="sha256:aaa111", require_artifact_identity=True),
        client=DockerClient(client=sdk),
    )
    assert check_match.status == CheckStatus.PASS
    assert art_match["status"] == ArtifactVerificationStatus.VERIFIED.value

    # Expected image digest mismatch -> MISMATCH + FAIL
    check_mismatch, art_mismatch = collect_docker_container_evidence(
        _sample_target(expected_image="sha256:bbb222", require_artifact_identity=True),
        client=DockerClient(client=sdk),
    )
    assert check_mismatch.status == CheckStatus.FAIL
    assert art_mismatch["status"] == ArtifactVerificationStatus.MISMATCH.value

    # Required artifact identity without expected_image -> UNVERIFIED + UNKNOWN
    check_unverified, art_unverified = collect_docker_container_evidence(
        _sample_target(expected_image=None, require_artifact_identity=True),
        client=DockerClient(client=sdk),
    )
    assert check_unverified.status == CheckStatus.UNKNOWN
    assert art_unverified["status"] == ArtifactVerificationStatus.UNVERIFIED.value

    # Malformed inspection payload -> UNKNOWN
    sdk_malformed = make_sdk_for_attrs(
        {"devopspilot-healthy": {"Id": "123", "State": "bad"}}
    )
    check_malformed, _ = collect_docker_container_evidence(
        _sample_target(), client=DockerClient(client=sdk_malformed)
    )
    assert check_malformed.status == CheckStatus.UNKNOWN


def test_configuration_validation_and_unknown_target(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DEVOPSPILOT_HEALTH_TARGETS_JSON", "{bad-json")
    with pytest.raises(ConfigurationError):
        load_health_targets()

    monkeypatch.setenv(
        "DEVOPSPILOT_HEALTH_TARGETS_JSON",
        '{"bad":{"url":"http://169.254.169.254/latest/meta-data/"}}',
    )
    with pytest.raises(ConfigurationError):
        load_health_targets()

    monkeypatch.delenv("DEVOPSPILOT_HEALTH_TARGETS_JSON", raising=False)
    monkeypatch.setenv(
        "DEVOPSPILOT_DEPLOYMENT_TARGETS_JSON",
        '{"t1":{"required_containers":["../bad"],"health_target":"local-app"}}',
    )
    with pytest.raises(ConfigurationError):
        load_deployment_targets()

    monkeypatch.delenv("DEVOPSPILOT_DEPLOYMENT_TARGETS_JSON", raising=False)
    res = evaluate_deployment_readiness("nonexistent-target")
    assert res.is_error is True
    assert res.structured_content["error"]["code"] == "READINESS_TARGET_ERROR"


def test_readiness_mcp_tools_end_to_end_mocked():
    target = _sample_target()
    health_target = HealthTargetConfig(
        name="local-app",
        url="http://127.0.0.1:8080/health",
        expected_status=200,
    )

    with (
        patch(
            "devopspilot.tools.readiness_tools.get_deployment_target",
            return_value=target,
        ),
        patch(
            "devopspilot.tools.readiness_tools.get_health_target",
            return_value=health_target,
        ),
        patch(
            "devopspilot.tools.readiness_tools.collect_github_pipeline_evidence",
            return_value=_make_check("github_pipeline", CheckStatus.PASS),
        ),
        patch(
            "devopspilot.tools.readiness_tools.collect_docker_container_evidence",
            return_value=(
                _make_check("docker_containers", CheckStatus.PASS),
                {"status": "NOT_REQUIRED", "pipeline_proves_running_container": False},
            ),
        ),
        patch(
            "devopspilot.tools.readiness_tools.collect_http_health_evidence",
            return_value=collect_http_health_evidence(
                health_target,
                client=HealthClient(
                    transport=httpx.MockTransport(lambda req: httpx.Response(200))
                ),
            ),
        ),
    ):
        eval_res = evaluate_deployment_readiness("devopspilot-local")
        req_res = get_deployment_requirements("devopspilot-local")

    assert eval_res.is_error is False
    assert eval_res.structured_content["decision"] == "READY"
    assert eval_res.structured_content["deployment_ready"] is True
    assert eval_res.structured_content["_security"]["source"] == "deployment_readiness"

    assert req_res.is_error is False
    assert req_res.structured_content["automatic_deployment"] is False
    assert req_res.structured_content["application"] == "devopspilot"


def test_prompt_and_server_capability_counts():
    prompt = assess_deployment_readiness("devopspilot", "development")
    assert "evaluate_deployment_readiness" in prompt
    assert "get_deployment_requirements" in prompt

    tools = mcp._tool_manager.list_tools()
    resources = mcp._resource_manager.list_resources()
    prompts = mcp._prompt_manager.list_prompts()
    assert len(tools) == 15
    assert len(resources) == 3
    assert len(prompts) == 3

    by_name = {t.name: t for t in tools}
    assert by_name["check_application_health"].annotations.open_world_hint is False
    assert by_name["evaluate_deployment_readiness"].annotations.open_world_hint is True
    assert by_name["get_deployment_requirements"].annotations.idempotent_hint is True


def test_artifact_identity_modes_distinguished():
    sdk = MagicMock()
    container = MagicMock()
    container.attrs = {
        "Id": "1234567890abcdef",
        "Name": "/devopspilot-healthy",
        "Image": "sha256:localid111",
        "Config": {"Image": "nginx:alpine"},
        "State": {
            "Status": "running",
            "Running": True,
            "Health": {"Status": "healthy"},
        },
    }
    sdk.containers.get.return_value = container
    docker_client = DockerClient(client=sdk)

    # Mutable tag with require_artifact_identity=True -> UNVERIFIED (UNKNOWN)
    check_tag_req, art_tag_req = collect_docker_container_evidence(
        _sample_target(expected_image="nginx:alpine", require_artifact_identity=True),
        client=docker_client,
    )
    assert check_tag_req.status == CheckStatus.UNKNOWN
    assert art_tag_req["status"] == ArtifactVerificationStatus.UNVERIFIED.value
    assert art_tag_req["verification_mode"] == "mutable_tag"
    assert art_tag_req["immutable_digest_verified"] is False
    assert art_tag_req["tag_matched"] is True

    # Immutable @sha256: digest match -> VERIFIED (PASS)
    container.attrs["Config"]["Image"] = "nginx@sha256:deadbeef"
    check_dig, art_dig = collect_docker_container_evidence(
        _sample_target(
            expected_image="nginx@sha256:deadbeef", require_artifact_identity=True
        ),
        client=docker_client,
    )
    assert check_dig.status == CheckStatus.PASS
    assert art_dig["status"] == ArtifactVerificationStatus.VERIFIED.value
    assert art_dig["verification_mode"] == "immutable_digest"
    assert art_dig["immutable_digest_verified"] is True


def test_container_port_binding_verification():
    sdk = MagicMock()
    container = MagicMock()
    container.attrs = {
        "Id": "1234567890abcdef",
        "Name": "/devopspilot-day5-http",
        "Image": "sha256:localid111",
        "Config": {"Image": "nginx:alpine"},
        "State": {
            "Status": "running",
            "Running": True,
            "Health": {"Status": "healthy"},
        },
        "NetworkSettings": {
            "Ports": {"80/tcp": [{"HostIp": "127.0.0.1", "HostPort": "18080"}]}
        },
    }
    sdk.containers.get.return_value = container
    docker_client = DockerClient(client=sdk)

    ok_health = HealthTargetConfig(name="ok", url="http://127.0.0.1:18080/")
    bad_health = HealthTargetConfig(name="bad", url="http://127.0.0.1:18081/")

    check_ok, _ = collect_docker_container_evidence(
        _sample_target(required_containers=("devopspilot-day5-http",)),
        client=docker_client,
        health_target=ok_health,
    )
    assert check_ok.status == CheckStatus.PASS
    assert check_ok.evidence["containers"][0]["port_binding_verified"] is True

    check_bad, _ = collect_docker_container_evidence(
        _sample_target(required_containers=("devopspilot-day5-http",)),
        client=docker_client,
        health_target=bad_health,
    )
    assert check_bad.status == CheckStatus.FAIL
    assert check_bad.evidence["containers"][0]["port_binding_verified"] is False

    # Non-loopback HostIp on same port must not verify loopback health endpoint
    container.attrs["NetworkSettings"]["Ports"] = {
        "80/tcp": [{"HostIp": "10.0.0.5", "HostPort": "18080"}]
    }
    check_non_loopback, _ = collect_docker_container_evidence(
        _sample_target(required_containers=("devopspilot-day5-http",)),
        client=docker_client,
        health_target=ok_health,
    )
    assert check_non_loopback.status == CheckStatus.FAIL
    assert (
        check_non_loopback.evidence["containers"][0]["port_binding_verified"] is False
    )


def test_explicit_run_id_cannot_bypass_policy():
    now = datetime(2026, 12, 29, 12, 0, 0, tzinfo=UTC)
    fresh_ts = (now - timedelta(minutes=5)).isoformat()
    stale_ts = (now - timedelta(hours=5)).isoformat()
    cfg = _sample_github_config()

    def make_run_client(run_payload: dict) -> GitHubClient:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/actions/runs/777"):
                return httpx.Response(200, json=run_payload)
            return httpx.Response(404, json={"message": "Not Found"})

        return GitHubClient(cfg, transport=httpx.MockTransport(handler))

    # Wrong workflow name on explicit run_id -> FAIL
    with make_run_client(
        {
            "id": 777,
            "name": "Other Workflow",
            "status": "completed",
            "conclusion": "success",
            "head_branch": "main",
            "head_sha": "abc1234",
            "updated_at": fresh_ts,
        }
    ) as client:
        res = collect_github_pipeline_evidence(
            _sample_target(), run_id=777, now=now, github_config=cfg, client=client
        )
    assert res.status == CheckStatus.FAIL

    # Stale timestamp on explicit run_id -> UNKNOWN
    with make_run_client(
        {
            "id": 777,
            "name": "Demo CI",
            "status": "completed",
            "conclusion": "success",
            "head_branch": "main",
            "head_sha": "abc1234",
            "updated_at": stale_ts,
        }
    ) as client:
        res = collect_github_pipeline_evidence(
            _sample_target(), run_id=777, now=now, github_config=cfg, client=client
        )
    assert res.status == CheckStatus.UNKNOWN

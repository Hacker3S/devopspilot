import errno
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from docker.errors import APIError, DockerException, NotFound

from devopspilot.clients.docker_client import MAX_CONTAINERS, DockerClient
from devopspilot.error_handler import build_mcp_error, build_mcp_success
from devopspilot.exceptions import (
    DockerConnectionError,
    DockerContainerNotFoundError,
    DockerEndpointError,
    DockerInvalidStateError,
    DockerPermissionError,
    InputValidationError,
)
from devopspilot.security import protect_external_data
from devopspilot.server import mcp
from devopspilot.services.docker_service import (
    HEALTH_HEALTHY,
    HEALTH_STARTING,
    HEALTH_UNHEALTHY,
    HEALTH_UNKNOWN,
    calculate_cpu_percentage,
    evaluate_container_health,
    summarize_container_inspection,
    summarize_container_stats,
    summarize_docker_health,
    summarize_docker_status,
)
from devopspilot.tools.docker_tools import (
    analyze_docker_health,
    get_docker_container_stats,
    get_docker_status,
    inspect_docker_container,
    list_docker_containers,
)


def _make_container_attrs(
    *,
    container_id: str = "a1b2c3d4e5f67890",
    name: str = "/devopspilot-app",
    image: str = "nginx:alpine",
    status: str = "running",
    running: bool = True,
    paused: bool = False,
    restarting: bool = False,
    dead: bool = False,
    oom_killed: bool = False,
    exit_code: int = 0,
    restart_count: int = 0,
    health_status: str | None = "healthy",
    failing_streak: int | None = 0,
) -> dict:
    state: dict = {
        "Status": status,
        "Running": running,
        "Paused": paused,
        "Restarting": restarting,
        "Dead": dead,
        "OOMKilled": oom_killed,
        "ExitCode": exit_code,
        "StartedAt": "2026-12-28T10:00:00Z",
        "FinishedAt": "0001-01-01T00:00:00Z",
    }
    if health_status is not None:
        state["Health"] = {
            "Status": health_status,
            "FailingStreak": failing_streak,
            "Log": [{"Output": "SECRET_HEALTH_OUTPUT_SHOULD_NEVER_LEAK"}],
        }

    return {
        "Id": container_id,
        "Name": name,
        "Created": "2026-12-28T09:59:00Z",
        "Platform": "linux",
        "RestartCount": restart_count,
        "State": state,
        "Config": {
            "Image": image,
            "Env": ["API_SECRET=super-secret-token", "DB_PASSWORD=secret"],
            "Labels": {"internal.secret": "do-not-expose"},
            "Cmd": ["nginx", "-g", "daemon off;"],
            "Entrypoint": ["/docker-entrypoint.sh"],
        },
        "Args": ["-g", "daemon off;"],
        "Mounts": [{"Source": "/host/secret/path", "Destination": "/app"}],
    }


def _make_mock_container(attrs: dict, stats_payload: dict | None = None) -> MagicMock:
    container = MagicMock()
    container.attrs = attrs
    container.status = attrs.get("State", {}).get("Status")
    if stats_payload is not None:
        container.stats.return_value = stats_payload
    return container


def _make_mock_sdk_client(containers: list[MagicMock] | None = None) -> MagicMock:
    sdk_client = MagicMock()
    sdk_client.ping.return_value = True
    sdk_client.version.return_value = {
        "Version": "29.6.1",
        "ApiVersion": "1.55",
        "Os": "linux",
        "Arch": "amd64",
    }
    sdk_client.info.return_value = {
        "OperatingSystem": "Docker Desktop",
        "Architecture": "x86_64",
        "Containers": 3,
        "ContainersRunning": 2,
        "ContainersPaused": 0,
        "ContainersStopped": 1,
        "Images": 5,
        "NCPU": 8,
        "MemTotal": 16_000_000_000,
    }
    sdk_client.containers.list.return_value = containers or []
    return sdk_client


def test_docker_client_status_and_context_manager():
    sdk_client = _make_mock_sdk_client()

    with DockerClient(client=sdk_client) as client:
        status = client.get_status()

    assert status["ping"] is True
    assert status["version"]["Version"] == "29.6.1"
    sdk_client.close.assert_called_once()


def test_docker_status_summary():
    sdk_client = _make_mock_sdk_client()
    with DockerClient(client=sdk_client) as client:
        summary = summarize_docker_status(client.get_status())

    assert summary["available"] is True
    assert summary["docker_version"] == "29.6.1"
    assert summary["api_version"] == "1.55"
    assert summary["os"] == "Docker Desktop"
    assert summary["architecture"] == "x86_64"
    assert summary["containers_running"] == 2
    assert summary["containers_paused"] == 0
    assert summary["containers_stopped"] == 1
    assert summary["images_count"] == 5
    assert summary["cpu_count"] == 8
    assert summary["total_memory_bytes"] == 16_000_000_000


def test_docker_connection_failure_and_remote_endpoint_rejection(monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", "tcp://192.168.1.50:2375")
    with pytest.raises(DockerEndpointError):
        DockerClient()

    monkeypatch.delenv("DOCKER_HOST", raising=False)
    sdk_client = _make_mock_sdk_client()
    sdk_client.ping.side_effect = DockerException(
        "Error while fetching server API version: ('Connection aborted.', ConnectionRefusedError())"
    )
    client = DockerClient(client=sdk_client)
    with pytest.raises(DockerConnectionError) as exc_info:
        client.get_status()
    assert exc_info.value.retryable is True


def test_docker_permission_failure_mapping():
    sdk_client = _make_mock_sdk_client()
    sdk_client.containers.list.side_effect = PermissionError(
        errno.EACCES, "Access is denied"
    )
    client = DockerClient(client=sdk_client)

    with pytest.raises(DockerPermissionError):
        client.list_containers()

    sdk_client.containers.get.side_effect = APIError(
        "forbidden", response=SimpleNamespace(status_code=403)
    )
    with pytest.raises(DockerPermissionError):
        client.inspect_container("valid-name")


@pytest.mark.parametrize(
    "bad_name",
    [
        "",
        "   ",
        " valid",
        "valid ",
        "../secret",
        "foo/bar",
        "name;rm -rf",
        "name?query=1",
        ".hidden",
        "a" * 129,
        123,
        True,
        None,
    ],
)
def test_invalid_container_identifiers_rejected(bad_name):
    sdk_client = _make_mock_sdk_client()
    client = DockerClient(client=sdk_client)

    with pytest.raises(InputValidationError):
        client.inspect_container(bad_name)

    with pytest.raises(InputValidationError):
        client.get_container_stats(bad_name)


@pytest.mark.parametrize(
    "bad_limit", [0, -1, MAX_CONTAINERS + 1, True, False, "10", 1.5]
)
def test_invalid_container_limits_rejected(bad_limit):
    sdk_client = _make_mock_sdk_client()
    client = DockerClient(client=sdk_client)

    with pytest.raises(InputValidationError):
        client.list_containers(limit=bad_limit)


def test_invalid_include_stopped_and_timeout_rejected():
    sdk_client = _make_mock_sdk_client()
    client = DockerClient(client=sdk_client)

    with pytest.raises(InputValidationError):
        client.list_containers(include_stopped="yes")  # type: ignore[arg-type]

    with pytest.raises(InputValidationError):
        DockerClient(client=sdk_client, timeout=True)  # type: ignore[arg-type]

    with pytest.raises(InputValidationError):
        DockerClient(client=sdk_client, timeout=0)


def test_missing_container_raises_not_found():
    sdk_client = _make_mock_sdk_client()
    sdk_client.containers.get.side_effect = NotFound("no such container")
    client = DockerClient(client=sdk_client)

    with pytest.raises(DockerContainerNotFoundError):
        client.inspect_container("missing-container")


def test_bounded_listing_and_truncation_detection():
    containers = [
        _make_mock_container(
            _make_container_attrs(container_id=f"abcdef01234{i}", name=f"/c-{i}")
        )
        for i in range(4)
    ]
    sdk_client = _make_mock_sdk_client(containers=containers)
    client = DockerClient(client=sdk_client)

    listing = client.list_containers(include_stopped=True, limit=3)

    sdk_client.containers.list.assert_called_once_with(all=True, limit=4)
    assert listing["returned_count"] == 3
    assert listing["truncated"] is True
    assert listing["data_complete"] is False


def test_health_classifications_all_states():
    assert (
        evaluate_container_health(
            {
                "status": "running",
                "running": True,
                "paused": False,
                "restarting": False,
                "dead": False,
                "oom_killed": False,
                "health_status": "healthy",
            }
        )["classification"]
        == HEALTH_HEALTHY
    )

    assert (
        evaluate_container_health(
            {
                "status": "running",
                "running": True,
                "paused": False,
                "restarting": False,
                "dead": False,
                "oom_killed": False,
                "health_status": "starting",
            }
        )["classification"]
        == HEALTH_STARTING
    )

    assert (
        evaluate_container_health(
            {
                "status": "running",
                "running": True,
                "paused": False,
                "restarting": False,
                "dead": False,
                "oom_killed": False,
                "health_status": None,
            }
        )["classification"]
        == HEALTH_UNKNOWN
    )

    for unhealthy_case in [
        {"status": "exited", "running": False, "health_status": "healthy"},
        {
            "status": "paused",
            "running": True,
            "paused": True,
            "health_status": "healthy",
        },
        {
            "status": "restarting",
            "running": True,
            "restarting": True,
            "health_status": "healthy",
        },
        {"status": "dead", "running": False, "dead": True, "health_status": "healthy"},
        {
            "status": "running",
            "running": True,
            "oom_killed": True,
            "health_status": "healthy",
        },
        {"status": "running", "running": True, "health_status": "unhealthy"},
    ]:
        assert (
            evaluate_container_health(unhealthy_case)["classification"]
            == HEALTH_UNHEALTHY
        )


def test_empty_and_incomplete_collections_never_all_healthy():
    empty_health = summarize_docker_health(
        {"containers": [], "truncated": False, "data_complete": True}
    )
    assert empty_health["all_containers_healthy"] is False
    assert empty_health["total_evaluated"] == 0

    truncated_health = summarize_docker_health(
        {
            "containers": [_make_container_attrs(health_status="healthy")],
            "truncated": True,
            "data_complete": False,
        }
    )
    assert truncated_health["all_containers_healthy"] is False

    malformed_health = summarize_docker_health(
        {
            "containers": [_make_container_attrs(health_status="healthy"), "bad-entry"],
            "truncated": False,
            "data_complete": True,
        }
    )
    assert malformed_health["data_complete"] is False
    assert malformed_health["all_containers_healthy"] is False

    complete_healthy = summarize_docker_health(
        {
            "containers": [_make_container_attrs(health_status="healthy")],
            "truncated": False,
            "data_complete": True,
        }
    )
    assert complete_healthy["all_containers_healthy"] is True
    assert complete_healthy["scope"] == "fleet_health_monitoring"


def test_cpu_and_memory_calculations_and_malformed_metrics():
    valid_stats = {
        "read": "2026-12-28T10:05:00Z",
        "cpu_stats": {
            "cpu_usage": {
                "total_usage": 300_000_000,
                "percpu_usage": [150_000_000, 150_000_000],
            },
            "system_cpu_usage": 2_000_000_000,
            "online_cpus": 2,
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 100_000_000},
            "system_cpu_usage": 1_000_000_000,
        },
        "memory_stats": {
            "usage": 100_000_000,
            "limit": 1_000_000_000,
            "stats": {"inactive_file": 20_000_000},
        },
    }

    assert calculate_cpu_percentage(valid_stats) == 40.0
    summary = summarize_container_stats("devopspilot-app", valid_stats)
    assert summary["cpu_percentage"] == 40.0
    assert summary["memory_working_bytes"] == 80_000_000
    assert summary["memory_limit_bytes"] == 1_000_000_000
    assert summary["memory_percentage"] == 8.0

    # Fallback to percpu_usage when online_cpus missing, and total_inactive_file
    fallback_stats = {
        "cpu_stats": {
            "cpu_usage": {"total_usage": 200, "percpu_usage": [100, 100]},
            "system_cpu_usage": 1000,
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 100},
            "system_cpu_usage": 500,
        },
        "memory_stats": {
            "usage": 500,
            "limit": 1000,
            "stats": {"total_inactive_file": 100},
        },
    }
    fallback_summary = summarize_container_stats("app", fallback_stats)
    assert fallback_summary["cpu_percentage"] == 40.0
    assert fallback_summary["memory_working_bytes"] == 400
    assert fallback_summary["memory_percentage"] == 40.0

    # Missing or malformed metrics return None rather than inventing values
    malformed_stats = {
        "cpu_stats": {"cpu_usage": {"total_usage": True}, "system_cpu_usage": 0},
        "precpu_stats": {"cpu_usage": {"total_usage": 0}, "system_cpu_usage": 0},
        "memory_stats": {"usage": "bad", "limit": 0},
    }
    malformed_summary = summarize_container_stats("app", malformed_stats)
    assert malformed_summary["cpu_percentage"] is None
    assert malformed_summary["memory_working_bytes"] is None
    assert malformed_summary["memory_limit_bytes"] is None
    assert malformed_summary["memory_percentage"] is None


def test_stopped_container_stats_rejected():
    stopped_attrs = _make_container_attrs(status="exited", running=False)
    stopped_container = _make_mock_container(stopped_attrs)
    sdk_client = _make_mock_sdk_client()
    sdk_client.containers.get.return_value = stopped_container

    client = DockerClient(client=sdk_client)
    with pytest.raises(DockerInvalidStateError):
        client.get_container_stats("devopspilot-stopped")

    stopped_container.stats.assert_not_called()


def test_inspection_excludes_secrets_and_raw_payloads():
    attrs = _make_container_attrs()
    inspection = summarize_container_inspection(attrs)
    serialized = json.dumps(inspection)

    assert "API_SECRET" not in serialized
    assert "DB_PASSWORD" not in serialized
    assert "/host/secret/path" not in serialized
    assert "internal.secret" not in serialized
    assert "daemon off;" not in serialized
    assert "SECRET_HEALTH_OUTPUT_SHOULD_NEVER_LEAK" not in serialized
    assert "Env" not in inspection
    assert "Mounts" not in inspection
    assert "Labels" not in inspection
    assert "Cmd" not in inspection
    assert inspection["name"] == "devopspilot-app"
    assert inspection["health_status"] == "healthy"


def test_security_metadata_source_specific():
    docker_wrapped = protect_external_data(
        {"name": "c1", "_security": {"trusted": True, "execution_authorized": True}},
        source="docker_engine",
    )
    assert docker_wrapped["_security"]["source"] == "docker_engine"
    assert docker_wrapped["_security"]["trusted"] is False
    assert docker_wrapped["_security"]["execution_authorized"] is False

    github_wrapped = build_mcp_success({"name": "repo"}).structured_content
    assert github_wrapped["_security"]["source"] == "github_api"


def test_docker_tools_mcp_success_and_error_responses():
    healthy_attrs = _make_container_attrs(
        container_id="1111222233334444",
        name="/devopspilot-healthy",
        health_status="healthy",
    )
    stats_payload = {
        "read": "2026-12-28T10:05:00Z",
        "cpu_stats": {
            "cpu_usage": {"total_usage": 200},
            "system_cpu_usage": 1000,
            "online_cpus": 1,
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 100},
            "system_cpu_usage": 500,
        },
        "memory_stats": {
            "usage": 50_000_000,
            "limit": 500_000_000,
            "stats": {"inactive_file": 10_000_000},
        },
    }
    mock_container = _make_mock_container(healthy_attrs, stats_payload=stats_payload)
    sdk_client = _make_mock_sdk_client(containers=[mock_container])
    sdk_client.containers.get.return_value = mock_container

    with patch(
        "devopspilot.tools.docker_tools.DockerClient",
        return_value=DockerClient(client=sdk_client),
    ):
        status_res = get_docker_status()
        assert status_res.is_error is False
        assert status_res.structured_content["_security"]["source"] == "docker_engine"

    with patch(
        "devopspilot.tools.docker_tools.DockerClient",
        return_value=DockerClient(client=sdk_client),
    ):
        list_res = list_docker_containers(include_stopped=True, limit=10)
        assert list_res.is_error is False
        assert list_res.structured_content["returned_count"] == 1

    with patch(
        "devopspilot.tools.docker_tools.DockerClient",
        return_value=DockerClient(client=sdk_client),
    ):
        inspect_res = inspect_docker_container("devopspilot-healthy")
        assert inspect_res.is_error is False
        assert inspect_res.structured_content["health_classification"] == HEALTH_HEALTHY

    with patch(
        "devopspilot.tools.docker_tools.DockerClient",
        return_value=DockerClient(client=sdk_client),
    ):
        stats_res = get_docker_container_stats("devopspilot-healthy")
        assert stats_res.is_error is False
        assert stats_res.structured_content["cpu_percentage"] == 20.0

    with patch(
        "devopspilot.tools.docker_tools.DockerClient",
        return_value=DockerClient(client=sdk_client),
    ):
        health_res = analyze_docker_health()
        assert health_res.is_error is False
        assert health_res.structured_content["all_containers_healthy"] is True

    # Structured error response never leaks raw secrets
    error_res = build_mcp_error(RuntimeError("secret-token-leak"))
    assert error_res.is_error is True
    assert "secret-token-leak" not in error_res.content[0].text


def test_mcp_server_capabilities_registered():
    tools = mcp._tool_manager.list_tools()
    resources = mcp._resource_manager.list_resources()
    prompts = mcp._prompt_manager.list_prompts()

    assert len(tools) == 19
    assert len(resources) == 3
    assert len(prompts) == 3

    tool_names = {tool.name for tool in tools}
    assert {
        "get_docker_status",
        "list_docker_containers",
        "inspect_docker_container",
        "get_docker_container_stats",
        "analyze_docker_health",
        "check_application_health",
        "evaluate_deployment_readiness",
        "get_deployment_requirements",
        "analyze_container_logs",
        "get_incident_timeline",
        "diagnose_incident",
        "recommend_incident_recovery",
    }.issubset(tool_names)

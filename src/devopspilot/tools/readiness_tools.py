import json

from mcp.types import CallToolResult, TextContent

from devopspilot.clients.health_client import HealthClient
from devopspilot.config import get_deployment_target, get_health_target
from devopspilot.error_handler import build_mcp_error, build_mcp_success
from devopspilot.services.readiness_service import (
    collect_docker_container_evidence,
    collect_github_pipeline_evidence,
    collect_http_health_evidence,
    evaluate_readiness_policy,
)


def check_application_health(target: str) -> CallToolResult:
    """Check an operator-allowlisted named application HTTP health target."""

    try:
        health_target = get_health_target(target)
        with HealthClient(timeout_seconds=health_target.timeout_seconds) as client:
            result = client.check_target(health_target)

        return build_mcp_success(
            result.to_dict(),
            source="http_health_check",
        )
    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)


def evaluate_deployment_readiness(
    target: str,
    run_id: int | None = None,
) -> CallToolResult:
    """Collect GitHub, Docker, and HTTP evidence for a target and evaluate readiness."""

    try:
        deployment_target = get_deployment_target(target)
        health_target = get_health_target(deployment_target.health_target)

        github_check = collect_github_pipeline_evidence(
            deployment_target,
            run_id=run_id,
        )
        docker_check, artifact_identity = collect_docker_container_evidence(
            deployment_target,
            health_target=health_target,
        )
        http_check = collect_http_health_evidence(health_target)

        evaluation = evaluate_readiness_policy(
            deployment_target,
            checks={
                "github_pipeline": github_check,
                "docker_containers": docker_check,
                "application_http_health": http_check,
            },
            artifact_identity=artifact_identity,
        )

        return build_mcp_success(
            evaluation.to_dict(),
            source="deployment_readiness",
        )
    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)


def get_deployment_requirements(target: str) -> CallToolResult:
    """Return configured readiness requirements for a named target without secrets."""

    try:
        deployment_target = get_deployment_target(target)
        health_target = get_health_target(deployment_target.health_target)

        payload = {
            **deployment_target.to_dict(),
            "health_endpoint": health_target.to_dict(),
            "mandatory_checks": [
                "github_pipeline",
                "docker_containers",
                "application_http_health",
            ],
            "automatic_deployment": False,
            "gate_scope_note": (
                "Running-candidate promotion gate: Docker and HTTP checks evaluate an "
                "already-running candidate, not an application that has never been deployed."
            ),
        }

        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(payload))],
            structured_content=payload,
            is_error=False,
        )
    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)

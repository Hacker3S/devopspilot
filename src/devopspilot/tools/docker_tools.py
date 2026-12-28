from typing import Any

from mcp.types import CallToolResult

from devopspilot.clients.docker_client import DockerClient
from devopspilot.error_handler import (
    build_mcp_error,
    build_mcp_success,
)
from devopspilot.exceptions import DockerContainerNotFoundError
from devopspilot.services.docker_service import (
    summarize_container_inspection,
    summarize_container_stats,
    summarize_containers,
    summarize_docker_health,
    summarize_docker_status,
)


def get_docker_status() -> CallToolResult:
    """Retrieve local Docker Engine status, version, and capacity summary."""

    try:
        with DockerClient() as client:
            status_payload = client.get_status()

        return build_mcp_success(
            summarize_docker_status(status_payload),
            source="docker_engine",
        )

    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)


def list_docker_containers(
    include_stopped: bool = True,
    limit: int = 20,
) -> CallToolResult:
    """List local Docker containers up to a bounded limit."""

    try:
        with DockerClient() as client:
            listing = client.list_containers(
                include_stopped=include_stopped,
                limit=limit,
            )

        return build_mcp_success(
            summarize_containers(listing),
            source="docker_engine",
        )

    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)


def inspect_docker_container(container: str) -> CallToolResult:
    """Inspect allowlisted runtime and health metadata for a Docker container."""

    try:
        with DockerClient() as client:
            attrs = client.inspect_container(container)

        return build_mcp_success(
            summarize_container_inspection(attrs),
            source="docker_engine",
        )

    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)


def get_docker_container_stats(container: str) -> CallToolResult:
    """Retrieve a single non-streaming CPU and memory stats snapshot."""

    try:
        with DockerClient() as client:
            stats = client.get_container_stats(container)

        return build_mcp_success(
            summarize_container_stats(container, stats),
            source="docker_engine",
        )

    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)


def analyze_docker_health(
    include_stopped: bool = True,
    limit: int = 50,
) -> CallToolResult:
    """Analyze fleet-wide Docker container health conservatively."""

    try:
        with DockerClient() as client:
            listing = client.list_containers(
                include_stopped=include_stopped,
                limit=limit,
            )

            enriched_containers: list[dict[str, Any]] = []
            data_complete = bool(listing.get("data_complete", False))

            for item in listing.get("containers", []):
                if not isinstance(item, dict):
                    data_complete = False
                    continue

                if isinstance(item.get("State"), dict):
                    enriched_containers.append(item)
                    continue

                container_id = item.get("Id")
                if isinstance(container_id, str) and container_id:
                    try:
                        enriched_containers.append(
                            client.inspect_container(container_id)
                        )
                    except DockerContainerNotFoundError:
                        data_complete = False
                        enriched_containers.append(item)
                else:
                    enriched_containers.append(item)

            enriched_listing = {
                **listing,
                "containers": enriched_containers,
                "data_complete": data_complete,
            }

        return build_mcp_success(
            summarize_docker_health(enriched_listing),
            source="docker_engine",
        )

    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)

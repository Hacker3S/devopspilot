import math
from typing import Any

HEALTH_HEALTHY = "HEALTHY"
HEALTH_UNHEALTHY = "UNHEALTHY"
HEALTH_STARTING = "STARTING"
HEALTH_UNKNOWN = "UNKNOWN"

_UNHEALTHY_STATUSES = frozenset(
    {"exited", "created", "dead", "paused", "restarting", "removing"}
)


def _is_finite_number(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
    )


def _extract_container_name(container: dict[str, Any]) -> str | None:
    raw_name = container.get("Name")
    if isinstance(raw_name, str) and raw_name:
        return raw_name.lstrip("/")

    raw_names = container.get("Names")
    if isinstance(raw_names, list) and raw_names:
        first = raw_names[0]
        if isinstance(first, str) and first:
            return first.lstrip("/")

    return None


def _extract_container_image(container: dict[str, Any]) -> str | None:
    config = container.get("Config")
    if isinstance(config, dict):
        config_image = config.get("Image")
        if isinstance(config_image, str) and config_image:
            return config_image

    image = container.get("Image")
    if isinstance(image, str) and image:
        return image

    return None


def _short_id(container_id: Any) -> str | None:
    if not isinstance(container_id, str) or not container_id:
        return None
    return container_id[:12]


def summarize_docker_status(status_payload: dict[str, Any]) -> dict[str, Any]:
    """Summarize Docker Engine availability, versions, and host capacity."""

    version = status_payload.get("version")
    version_dict = version if isinstance(version, dict) else {}

    info = status_payload.get("info")
    info_dict = info if isinstance(info, dict) else {}

    return {
        "available": bool(status_payload.get("ping", False)),
        "docker_version": version_dict.get("Version") or info_dict.get("ServerVersion"),
        "api_version": version_dict.get("ApiVersion"),
        "os": info_dict.get("OperatingSystem") or version_dict.get("Os"),
        "architecture": info_dict.get("Architecture") or version_dict.get("Arch"),
        "containers_total": info_dict.get("Containers"),
        "containers_running": info_dict.get("ContainersRunning"),
        "containers_paused": info_dict.get("ContainersPaused"),
        "containers_stopped": info_dict.get("ContainersStopped"),
        "images_count": info_dict.get("Images"),
        "cpu_count": info_dict.get("NCPU"),
        "total_memory_bytes": info_dict.get("MemTotal"),
    }


def evaluate_container_health(container_summary: dict[str, Any]) -> dict[str, str]:
    """Classify container health from allowlisted runtime and health-check fields."""

    status = container_summary.get("status")
    normalized_status = status.lower() if isinstance(status, str) else None
    running = container_summary.get("running")
    paused = container_summary.get("paused")
    restarting = container_summary.get("restarting")
    dead = container_summary.get("dead")
    oom_killed = container_summary.get("oom_killed")
    health_status = container_summary.get("health_status")
    normalized_health = (
        health_status.lower() if isinstance(health_status, str) else None
    )

    if oom_killed is True:
        return {
            "classification": HEALTH_UNHEALTHY,
            "reason": "Container was terminated due to out-of-memory (OOMKilled).",
        }

    if dead is True or normalized_status == "dead":
        return {
            "classification": HEALTH_UNHEALTHY,
            "reason": "Container is in a dead state.",
        }

    if paused is True or normalized_status == "paused":
        return {
            "classification": HEALTH_UNHEALTHY,
            "reason": "Container is paused.",
        }

    if restarting is True or normalized_status == "restarting":
        return {
            "classification": HEALTH_UNHEALTHY,
            "reason": "Container is restarting.",
        }

    if running is False or normalized_status in _UNHEALTHY_STATUSES:
        return {
            "classification": HEALTH_UNHEALTHY,
            "reason": "Container is not running.",
        }

    if normalized_health == "unhealthy":
        return {
            "classification": HEALTH_UNHEALTHY,
            "reason": "Container health check is failing.",
        }

    if running is True and normalized_health == "starting":
        return {
            "classification": HEALTH_STARTING,
            "reason": "Container is running and its health check is still starting.",
        }

    if running is True and normalized_health == "healthy":
        return {
            "classification": HEALTH_HEALTHY,
            "reason": "Container is running and its health check is passing.",
        }

    return {
        "classification": HEALTH_UNKNOWN,
        "reason": "Container lacks sufficient health-check evidence.",
    }


def summarize_container(container: dict[str, Any]) -> dict[str, Any]:
    """Extract an allowlisted summary for a single Docker container."""

    raw_state = container.get("State")
    if isinstance(raw_state, dict):
        status = raw_state.get("Status")
        running = raw_state.get("Running")
        paused = raw_state.get("Paused")
        restarting = raw_state.get("Restarting")
        dead = raw_state.get("Dead")
        oom_killed = raw_state.get("OOMKilled")
        exit_code = raw_state.get("ExitCode")
        started_at = raw_state.get("StartedAt")
        finished_at = raw_state.get("FinishedAt")
        health = raw_state.get("Health")
        health_dict = health if isinstance(health, dict) else {}
        health_status = health_dict.get("Status")
        failing_streak = health_dict.get("FailingStreak")
    elif isinstance(raw_state, str):
        normalized = raw_state.lower()
        status = raw_state
        running = normalized == "running"
        paused = normalized == "paused"
        restarting = normalized == "restarting"
        dead = normalized == "dead"
        oom_killed = None
        exit_code = None
        started_at = None
        finished_at = None
        health_status = None
        failing_streak = None
    else:
        status = container.get("Status")
        running = None
        paused = None
        restarting = None
        dead = None
        oom_killed = None
        exit_code = None
        started_at = None
        finished_at = None
        health_status = None
        failing_streak = None

    summary: dict[str, Any] = {
        "id": _short_id(container.get("Id")),
        "name": _extract_container_name(container),
        "image": _extract_container_image(container),
        "status": status,
        "running": running,
        "paused": paused,
        "restarting": restarting,
        "dead": dead,
        "oom_killed": oom_killed,
        "exit_code": exit_code,
        "restart_count": container.get("RestartCount"),
        "health_status": health_status,
        "failing_streak": failing_streak,
        "created_at": container.get("Created"),
        "started_at": started_at,
        "finished_at": finished_at,
    }

    health_eval = evaluate_container_health(summary)
    summary["health_classification"] = health_eval["classification"]
    summary["health_reason"] = health_eval["reason"]
    return summary


def summarize_containers(listing: dict[str, Any]) -> dict[str, Any]:
    """Summarize a bounded container listing with completeness metadata."""

    raw_containers = listing.get("containers", [])
    has_valid_list = isinstance(raw_containers, list) and all(
        isinstance(item, dict) for item in raw_containers
    )
    containers = (
        [summarize_container(item) for item in raw_containers if isinstance(item, dict)]
        if isinstance(raw_containers, list)
        else []
    )
    data_complete = bool(listing.get("data_complete", False)) and has_valid_list

    return {
        "returned_count": len(containers),
        "limit": listing.get("limit"),
        "include_stopped": listing.get("include_stopped"),
        "truncated": bool(listing.get("truncated", False)),
        "data_complete": data_complete,
        "containers": containers,
    }


def summarize_container_inspection(container: dict[str, Any]) -> dict[str, Any]:
    """Produce a strictly allowlisted inspection summary for a container.

    Excludes environment variables, credentials, host mount paths, labels,
    command arguments, raw health-check output, and raw payloads.
    """

    summary = summarize_container(container)
    summary["platform"] = container.get("Platform")
    summary["has_healthcheck"] = summary["health_status"] is not None
    return summary


def calculate_cpu_percentage(stats: dict[str, Any]) -> float | None:
    """Calculate container CPU percentage from Docker stats deltas.

    Returns None when required metrics are missing, malformed, or unsupported.
    """

    if not isinstance(stats, dict):
        return None

    cpu_stats = stats.get("cpu_stats")
    precpu_stats = stats.get("precpu_stats")
    if not isinstance(cpu_stats, dict) or not isinstance(precpu_stats, dict):
        return None

    cpu_usage = cpu_stats.get("cpu_usage")
    precpu_usage = precpu_stats.get("cpu_usage")
    if not isinstance(cpu_usage, dict) or not isinstance(precpu_usage, dict):
        return None

    total_usage = cpu_usage.get("total_usage")
    pretotal_usage = precpu_usage.get("total_usage")
    system_cpu_usage = cpu_stats.get("system_cpu_usage")
    presystem_cpu_usage = precpu_stats.get("system_cpu_usage")

    if not (
        _is_finite_number(total_usage)
        and _is_finite_number(pretotal_usage)
        and _is_finite_number(system_cpu_usage)
        and _is_finite_number(presystem_cpu_usage)
    ):
        return None

    if (
        total_usage < 0
        or pretotal_usage < 0
        or system_cpu_usage < 0
        or presystem_cpu_usage < 0
    ):
        return None

    cpu_delta = total_usage - pretotal_usage
    system_delta = system_cpu_usage - presystem_cpu_usage

    if cpu_delta < 0 or system_delta <= 0:
        return None

    online_cpus = cpu_stats.get("online_cpus")
    if not _is_finite_number(online_cpus) or online_cpus <= 0:
        percpu_usage = cpu_usage.get("percpu_usage")
        if isinstance(percpu_usage, list) and len(percpu_usage) > 0:
            online_cpus = len(percpu_usage)
        else:
            return None

    return round((cpu_delta / system_delta) * online_cpus * 100.0, 2)


def summarize_container_stats(
    container: str,
    stats: dict[str, Any],
) -> dict[str, Any]:
    """Summarize container CPU and memory resource usage from a stats snapshot."""

    cpu_percentage = calculate_cpu_percentage(stats)

    memory_stats = stats.get("memory_stats") if isinstance(stats, dict) else None
    memory_dict = memory_stats if isinstance(memory_stats, dict) else {}

    raw_usage = memory_dict.get("usage")
    raw_limit = memory_dict.get("limit")
    detail_stats = memory_dict.get("stats")
    detail_dict = detail_stats if isinstance(detail_stats, dict) else {}

    inactive_file = detail_dict.get("inactive_file")
    if not _is_finite_number(inactive_file) or inactive_file < 0:
        inactive_file = detail_dict.get("total_inactive_file")

    memory_working_bytes: int | float | None = None
    if _is_finite_number(raw_usage) and raw_usage >= 0:
        if _is_finite_number(inactive_file) and inactive_file >= 0:
            memory_working_bytes = max(0, raw_usage - inactive_file)
        else:
            memory_working_bytes = raw_usage

    memory_limit_bytes: int | float | None = (
        raw_limit if _is_finite_number(raw_limit) and raw_limit > 0 else None
    )

    memory_percentage: float | None = None
    if memory_working_bytes is not None and memory_limit_bytes is not None:
        memory_percentage = round(
            (memory_working_bytes / memory_limit_bytes) * 100.0,
            2,
        )

    return {
        "container": container,
        "read_at": stats.get("read") if isinstance(stats, dict) else None,
        "cpu_percentage": cpu_percentage,
        "memory_working_bytes": memory_working_bytes,
        "memory_limit_bytes": memory_limit_bytes,
        "memory_percentage": memory_percentage,
        "limitations": (
            "CPU percentage requires valid non-zero system CPU deltas; "
            "memory working usage subtracts Linux cgroup inactive_file cache when available "
            "and may return null on unsupported platforms or missing metrics."
        ),
    }


def summarize_docker_health(listing: dict[str, Any]) -> dict[str, Any]:
    """Evaluate fleet-wide Docker container health conservatively."""

    summarized = summarize_containers(listing)
    containers = summarized["containers"]

    counts = {
        HEALTH_HEALTHY: 0,
        HEALTH_UNHEALTHY: 0,
        HEALTH_STARTING: 0,
        HEALTH_UNKNOWN: 0,
    }

    for container in containers:
        classification = container.get("health_classification", HEALTH_UNKNOWN)
        if classification in counts:
            counts[classification] += 1
        else:
            counts[HEALTH_UNKNOWN] += 1

    total_evaluated = len(containers)
    truncated = summarized["truncated"]
    data_complete = summarized["data_complete"]

    all_containers_healthy = (
        data_complete
        and not truncated
        and total_evaluated > 0
        and counts[HEALTH_UNHEALTHY] == 0
        and counts[HEALTH_STARTING] == 0
        and counts[HEALTH_UNKNOWN] == 0
        and counts[HEALTH_HEALTHY] == total_evaluated
    )

    return {
        "scope": "fleet_health_monitoring",
        "scope_note": (
            "Evaluates fleet-wide container health across inspected containers; "
            "deployment-specific readiness gating is planned for Day 5."
        ),
        "total_evaluated": total_evaluated,
        "healthy_count": counts[HEALTH_HEALTHY],
        "unhealthy_count": counts[HEALTH_UNHEALTHY],
        "starting_count": counts[HEALTH_STARTING],
        "unknown_count": counts[HEALTH_UNKNOWN],
        "truncated": truncated,
        "data_complete": data_complete,
        "all_containers_healthy": all_containers_healthy,
        "containers": containers,
    }

from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from devopspilot.clients.docker_client import DockerClient
from devopspilot.clients.github_client import GitHubClient
from devopspilot.clients.health_client import HealthClient
from devopspilot.config import GitHubConfig, load_github_config
from devopspilot.exceptions import (
    DevOpsPilotError,
    DockerContainerNotFoundError,
    DockerError,
    GitHubAPIError,
    InputValidationError,
)
from devopspilot.models.readiness import (
    ArtifactVerificationStatus,
    CheckResult,
    CheckStatus,
    DeploymentTargetConfig,
    HealthTargetConfig,
    ReadinessDecision,
    ReadinessEvaluationResult,
)
from devopspilot.services.docker_service import (
    HEALTH_HEALTHY,
    HEALTH_UNHEALTHY,
    summarize_container_inspection,
)
from devopspilot.services.github_service import (
    summarize_workflow_jobs,
    summarize_workflow_run,
)

REQUIRED_CHECK_NAMES = (
    "github_pipeline",
    "docker_containers",
    "application_http_health",
)

_FAILED_RUN_CONCLUSIONS = frozenset(
    {"failure", "cancelled", "timed_out", "startup_failure", "action_required"}
)


def _parse_iso_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _resolve_github_config(
    target: DeploymentTargetConfig,
    github_config: GitHubConfig | None,
) -> GitHubConfig:
    base_config = github_config if github_config is not None else load_github_config()
    owner = target.github_owner or base_config.owner
    repo = target.github_repo or base_config.repo
    if owner == base_config.owner and repo == base_config.repo:
        return base_config
    return GitHubConfig(
        token=base_config.token,
        owner=owner,
        repo=repo,
        base_url=base_config.base_url,
        timeout=base_config.timeout,
    )


def _select_workflow(
    workflows: list[dict[str, Any]],
    configured_workflow: str,
) -> dict[str, Any] | None:
    for wf in workflows:
        if not isinstance(wf, dict):
            continue
        name = wf.get("name")
        path = wf.get("path")
        if name == configured_workflow or path == configured_workflow:
            return wf
        if isinstance(path, str) and path.endswith(f"/{configured_workflow}"):
            return wf
    return None


def collect_github_pipeline_evidence(
    target: DeploymentTargetConfig,
    *,
    run_id: int | None = None,
    now: datetime | None = None,
    github_config: GitHubConfig | None = None,
    client: GitHubClient | None = None,
) -> CheckResult:
    """Collect and validate GitHub Actions pipeline evidence for a deployment target."""

    if run_id is not None and (type(run_id) is not int or run_id < 1):
        raise InputValidationError("run_id must be a positive integer.")

    eval_now = (now or datetime.now(UTC)).astimezone(UTC)
    checked_at = eval_now.isoformat()

    try:
        resolved_config = _resolve_github_config(target, github_config)
    except ValueError:
        return CheckResult(
            name="github_pipeline",
            status=CheckStatus.UNKNOWN,
            reason="GitHub configuration is missing or incomplete.",
            checked_at=checked_at,
            evidence={
                "configured_workflow": target.github_workflow,
                "configured_branch": target.github_branch,
            },
        )

    owns_client = client is None
    try:
        gh_client = client if client is not None else GitHubClient(resolved_config)
        try:
            selected_run: dict[str, Any] | None = None

            if run_id is not None:
                selected_run = gh_client.get_workflow_run(run_id)
            else:
                workflow_id: int | None = None
                if target.github_workflow is not None:
                    wf_response = gh_client.list_workflows(limit=100)
                    workflows = wf_response.get("workflows", [])
                    if not isinstance(workflows, list):
                        return CheckResult(
                            name="github_pipeline",
                            status=CheckStatus.UNKNOWN,
                            reason="Malformed workflow listing from GitHub API.",
                            checked_at=checked_at,
                            evidence={},
                        )
                    matched_wf = _select_workflow(workflows, target.github_workflow)
                    if matched_wf is None:
                        return CheckResult(
                            name="github_pipeline",
                            status=CheckStatus.UNKNOWN,
                            reason=(
                                f"Configured workflow '{target.github_workflow}' was not found; "
                                "refusing to select an unrelated workflow."
                            ),
                            checked_at=checked_at,
                            evidence={
                                "configured_workflow": target.github_workflow,
                                "configured_branch": target.github_branch,
                            },
                        )
                    workflow_id = matched_wf.get("id")

                runs_response = gh_client.list_workflow_runs(
                    limit=20,
                    branch=target.github_branch,
                )
                raw_runs = runs_response.get("workflow_runs", [])
                if not isinstance(raw_runs, list):
                    return CheckResult(
                        name="github_pipeline",
                        status=CheckStatus.UNKNOWN,
                        reason="Malformed workflow runs listing from GitHub API.",
                        checked_at=checked_at,
                        evidence={},
                    )

                for candidate in raw_runs:
                    if not isinstance(candidate, dict):
                        continue
                    if (
                        workflow_id is not None
                        and candidate.get("workflow_id") != workflow_id
                    ):
                        continue
                    if (
                        target.github_branch is not None
                        and candidate.get("head_branch") != target.github_branch
                    ):
                        continue
                    selected_run = candidate
                    break

                if selected_run is None:
                    return CheckResult(
                        name="github_pipeline",
                        status=CheckStatus.UNKNOWN,
                        reason=(
                            "No matching workflow run found for configured workflow and branch."
                        ),
                        checked_at=checked_at,
                        evidence={
                            "configured_workflow": target.github_workflow,
                            "configured_branch": target.github_branch,
                        },
                    )

            run_summary = summarize_workflow_run(selected_run)
            selected_run_id = run_summary.get("id")
            if type(selected_run_id) is not int or selected_run_id < 1:
                return CheckResult(
                    name="github_pipeline",
                    status=CheckStatus.UNKNOWN,
                    reason="Selected workflow run is missing a valid run ID.",
                    checked_at=checked_at,
                    evidence={"run": run_summary},
                )

            # Verify workflow and branch identity when explicitly supplied run_id is used.
            if (
                target.github_branch is not None
                and run_summary.get("branch") != target.github_branch
            ):
                return CheckResult(
                    name="github_pipeline",
                    status=CheckStatus.FAIL,
                    reason=(
                        f"Workflow run branch '{run_summary.get('branch')}' does not match "
                        f"required branch '{target.github_branch}'."
                    ),
                    checked_at=checked_at,
                    evidence_timestamp=run_summary.get("updated_at")
                    or run_summary.get("created_at"),
                    evidence={"run": run_summary},
                )

            if target.github_workflow is not None:
                run_name = run_summary.get("name")
                run_path = selected_run.get("path")
                matches_name = run_name == target.github_workflow
                matches_path = isinstance(run_path, str) and (
                    run_path == target.github_workflow
                    or run_path.endswith(f"/{target.github_workflow}")
                )
                if not (matches_name or matches_path):
                    return CheckResult(
                        name="github_pipeline",
                        status=CheckStatus.FAIL,
                        reason=(
                            f"Workflow '{run_name}' does not match required workflow "
                            f"'{target.github_workflow}'."
                        ),
                        checked_at=checked_at,
                        evidence_timestamp=run_summary.get("updated_at")
                        or run_summary.get("created_at"),
                        evidence={"run": run_summary},
                    )

            if target.expected_commit_sha is not None:
                actual_sha = run_summary.get("commit_sha")
                if not isinstance(actual_sha, str) or not actual_sha.strip():
                    return CheckResult(
                        name="github_pipeline",
                        status=CheckStatus.UNKNOWN,
                        reason="Workflow run commit SHA is missing; expected commit cannot be verified.",
                        checked_at=checked_at,
                        evidence_timestamp=run_summary.get("updated_at")
                        or run_summary.get("created_at"),
                        evidence={"run": run_summary},
                    )
                if not actual_sha.lower().startswith(
                    target.expected_commit_sha.lower()
                ):
                    return CheckResult(
                        name="github_pipeline",
                        status=CheckStatus.FAIL,
                        reason=(
                            f"Workflow run commit SHA '{actual_sha}' does not match "
                            f"expected commit '{target.expected_commit_sha}'."
                        ),
                        checked_at=checked_at,
                        evidence_timestamp=run_summary.get("updated_at")
                        or run_summary.get("created_at"),
                        evidence={"run": run_summary},
                    )

            evidence_ts_raw = run_summary.get("updated_at") or run_summary.get(
                "created_at"
            )
            evidence_dt = _parse_iso_timestamp(evidence_ts_raw)
            if evidence_dt is None:
                return CheckResult(
                    name="github_pipeline",
                    status=CheckStatus.UNKNOWN,
                    reason="Workflow run timestamp is missing or invalid; freshness cannot be verified.",
                    checked_at=checked_at,
                    evidence={"run": run_summary},
                )

            status = run_summary.get("status")
            conclusion = run_summary.get("conclusion")

            if status != "completed":
                return CheckResult(
                    name="github_pipeline",
                    status=CheckStatus.UNKNOWN,
                    reason=f"Workflow run is in '{status}' state and has not completed.",
                    checked_at=checked_at,
                    evidence_timestamp=evidence_ts_raw,
                    evidence={"run": run_summary},
                )

            if conclusion in _FAILED_RUN_CONCLUSIONS:
                return CheckResult(
                    name="github_pipeline",
                    status=CheckStatus.FAIL,
                    reason=f"Workflow run concluded with '{conclusion}'.",
                    checked_at=checked_at,
                    evidence_timestamp=evidence_ts_raw,
                    evidence={"run": run_summary},
                )

            if conclusion != "success":
                return CheckResult(
                    name="github_pipeline",
                    status=CheckStatus.UNKNOWN,
                    reason=f"Workflow run conclusion '{conclusion}' is inconclusive.",
                    checked_at=checked_at,
                    evidence_timestamp=evidence_ts_raw,
                    evidence={"run": run_summary},
                )

            age_seconds = (eval_now - evidence_dt).total_seconds()
            if age_seconds > target.freshness_policy.max_age_seconds:
                return CheckResult(
                    name="github_pipeline",
                    status=CheckStatus.UNKNOWN,
                    reason=(
                        f"GitHub pipeline evidence is stale ({int(age_seconds)}s old; "
                        f"max allowed {target.freshness_policy.max_age_seconds}s)."
                    ),
                    checked_at=checked_at,
                    evidence_timestamp=evidence_ts_raw,
                    evidence={
                        "run": run_summary,
                        "age_seconds": int(age_seconds),
                        "max_age_seconds": target.freshness_policy.max_age_seconds,
                    },
                )

            if age_seconds < -300:
                return CheckResult(
                    name="github_pipeline",
                    status=CheckStatus.UNKNOWN,
                    reason="Workflow run timestamp is in the future; evidence is inconclusive.",
                    checked_at=checked_at,
                    evidence_timestamp=evidence_ts_raw,
                    evidence={"run": run_summary},
                )

            jobs_response = gh_client.list_workflow_jobs(selected_run_id)
            jobs_summary = summarize_workflow_jobs(jobs_response)

            evidence_payload = {
                "run": run_summary,
                "jobs": {
                    "total_count": jobs_summary.get("total_count"),
                    "returned_count": jobs_summary.get("returned_count"),
                    "data_complete": jobs_summary.get("data_complete"),
                    "successful_jobs": jobs_summary.get("successful_jobs"),
                    "failed_jobs": jobs_summary.get("failed_jobs"),
                    "pending_jobs": jobs_summary.get("pending_jobs"),
                    "other_jobs": jobs_summary.get("other_jobs"),
                    "all_jobs_successful": jobs_summary.get("all_jobs_successful"),
                },
                "age_seconds": max(0, int(age_seconds)),
            }

            if (
                jobs_summary.get("failed_jobs", 0) > 0
                or jobs_summary.get("other_jobs", 0) > 0
            ):
                return CheckResult(
                    name="github_pipeline",
                    status=CheckStatus.FAIL,
                    reason="One or more workflow jobs failed or did not succeed.",
                    checked_at=checked_at,
                    evidence_timestamp=evidence_ts_raw,
                    evidence=evidence_payload,
                )

            if jobs_summary.get("pending_jobs", 0) > 0:
                return CheckResult(
                    name="github_pipeline",
                    status=CheckStatus.UNKNOWN,
                    reason="One or more workflow jobs are still pending.",
                    checked_at=checked_at,
                    evidence_timestamp=evidence_ts_raw,
                    evidence=evidence_payload,
                )

            if (
                not jobs_summary.get("data_complete")
                or jobs_summary.get("returned_count", 0) == 0
            ):
                return CheckResult(
                    name="github_pipeline",
                    status=CheckStatus.UNKNOWN,
                    reason="Workflow job evidence is incomplete or empty.",
                    checked_at=checked_at,
                    evidence_timestamp=evidence_ts_raw,
                    evidence=evidence_payload,
                )

            if jobs_summary.get("all_jobs_successful") is True:
                return CheckResult(
                    name="github_pipeline",
                    status=CheckStatus.PASS,
                    reason="Configured GitHub workflow run and all jobs succeeded within freshness policy.",
                    checked_at=checked_at,
                    evidence_timestamp=evidence_ts_raw,
                    evidence=evidence_payload,
                )

            return CheckResult(
                name="github_pipeline",
                status=CheckStatus.UNKNOWN,
                reason="Workflow job results were inconclusive.",
                checked_at=checked_at,
                evidence_timestamp=evidence_ts_raw,
                evidence=evidence_payload,
            )

        finally:
            if owns_client:
                gh_client.close()

    except GitHubAPIError as error:
        return CheckResult(
            name="github_pipeline",
            status=CheckStatus.UNKNOWN,
            reason=f"GitHub API evidence unavailable: {error.public_message}",
            checked_at=checked_at,
            evidence={"error_code": error.code},
        )
    except DevOpsPilotError as error:
        return CheckResult(
            name="github_pipeline",
            status=CheckStatus.UNKNOWN,
            reason=f"GitHub evidence collection failed: {error.public_message}",
            checked_at=checked_at,
            evidence={"error_code": error.code},
        )


def _evaluate_container_artifact(
    target: DeploymentTargetConfig,
    summary: dict[str, Any],
    image_id: str | None,
) -> tuple[ArtifactVerificationStatus, str | None, dict[str, Any]]:
    """Distinguish immutable digest, local image ID, and mutable tag matching."""

    if target.expected_image is None:
        if target.require_artifact_identity:
            return (
                ArtifactVerificationStatus.UNVERIFIED,
                "Artifact identity is required by policy, but no expected image/digest is configured.",
                {
                    "verification_mode": "none",
                    "immutable_digest_verified": False,
                    "image_id_matched": None,
                    "tag_matched": None,
                },
            )
        return (
            ArtifactVerificationStatus.NOT_REQUIRED,
            None,
            {
                "verification_mode": "none",
                "immutable_digest_verified": False,
                "image_id_matched": None,
                "tag_matched": None,
            },
        )

    expected = target.expected_image
    actual_image = summary.get("image")

    # 1. Immutable digest reference (e.g. nginx@sha256:...)
    if "@sha256:" in expected:
        if not isinstance(actual_image, str) or not actual_image:
            return (
                ArtifactVerificationStatus.UNVERIFIED,
                "Container image reference is unavailable to verify immutable digest.",
                {
                    "verification_mode": "immutable_digest",
                    "immutable_digest_verified": False,
                    "image_id_matched": None,
                    "tag_matched": None,
                },
            )
        if actual_image != expected:
            return (
                ArtifactVerificationStatus.MISMATCH,
                f"Container image '{actual_image}' does not match expected immutable digest '{expected}'.",
                {
                    "verification_mode": "immutable_digest",
                    "immutable_digest_verified": False,
                    "image_id_matched": None,
                    "tag_matched": None,
                },
            )
        return (
            ArtifactVerificationStatus.VERIFIED,
            None,
            {
                "verification_mode": "immutable_digest",
                "immutable_digest_verified": True,
                "image_id_matched": None,
                "tag_matched": None,
            },
        )

    # 2. Local Docker image ID (sha256:...)
    if expected.startswith("sha256:"):
        if not image_id:
            return (
                ArtifactVerificationStatus.UNVERIFIED,
                "Container local image ID is unavailable to verify expected artifact identity.",
                {
                    "verification_mode": "local_image_id",
                    "immutable_digest_verified": False,
                    "image_id_matched": None,
                    "tag_matched": None,
                },
            )
        if image_id != expected:
            return (
                ArtifactVerificationStatus.MISMATCH,
                f"Container local image ID '{image_id}' does not match expected '{expected}'.",
                {
                    "verification_mode": "local_image_id",
                    "immutable_digest_verified": False,
                    "image_id_matched": False,
                    "tag_matched": None,
                },
            )
        return (
            ArtifactVerificationStatus.VERIFIED,
            None,
            {
                "verification_mode": "local_image_id",
                "immutable_digest_verified": False,
                "image_id_matched": True,
                "tag_matched": None,
            },
        )

    # 3. Mutable tag (e.g. nginx:alpine) - never treated as immutable verification
    if not isinstance(actual_image, str) or not actual_image:
        return (
            ArtifactVerificationStatus.UNVERIFIED,
            "Container image tag is unavailable.",
            {
                "verification_mode": "mutable_tag",
                "immutable_digest_verified": False,
                "image_id_matched": None,
                "tag_matched": None,
            },
        )
    if actual_image != expected:
        return (
            ArtifactVerificationStatus.MISMATCH,
            f"Container image tag '{actual_image}' does not match expected '{expected}'.",
            {
                "verification_mode": "mutable_tag",
                "immutable_digest_verified": False,
                "image_id_matched": None,
                "tag_matched": False,
            },
        )
    if target.require_artifact_identity:
        return (
            ArtifactVerificationStatus.UNVERIFIED,
            (
                f"Container image tag '{actual_image}' matched, but mutable tags do not "
                "provide immutable artifact verification."
            ),
            {
                "verification_mode": "mutable_tag",
                "immutable_digest_verified": False,
                "image_id_matched": None,
                "tag_matched": True,
            },
        )
    return (
        ArtifactVerificationStatus.NOT_REQUIRED,
        None,
        {
            "verification_mode": "mutable_tag",
            "immutable_digest_verified": False,
            "image_id_matched": None,
            "tag_matched": True,
        },
    )


def _verify_container_port_binding(
    attrs: dict[str, Any],
    health_target: HealthTargetConfig | None,
) -> tuple[bool | None, str | None]:
    """Verify whether a container's published host port matches the health target port."""

    if health_target is None:
        return None, None

    parsed = urlsplit(health_target.url)
    target_port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)

    network_settings = attrs.get("NetworkSettings")
    if not isinstance(network_settings, dict):
        return None, None

    ports = network_settings.get("Ports")
    if not isinstance(ports, dict) or not ports:
        return None, None

    published_ports: list[str] = []
    for bindings in ports.values():
        if not isinstance(bindings, list):
            continue
        for binding in bindings:
            if not isinstance(binding, dict):
                continue
            host_port = binding.get("HostPort")
            host_ip = binding.get("HostIp", "")
            if not isinstance(host_port, str) or not host_port.isdigit():
                continue
            if not isinstance(host_ip, str):
                continue
            published_ports.append(host_port)
            if host_ip in {
                "",
                "127.0.0.1",
                "::1",
                "0.0.0.0",
                "::",
            } and host_port == str(target_port):
                return True, None

    if not published_ports:
        return None, None

    return (
        False,
        f"Container published host ports {published_ports} do not match configured health target port {target_port}.",
    )


def collect_docker_container_evidence(
    target: DeploymentTargetConfig,
    *,
    now: datetime | None = None,
    client: DockerClient | None = None,
    health_target: HealthTargetConfig | None = None,
) -> tuple[CheckResult, dict[str, Any]]:
    """Collect Docker health and artifact identity evidence for required target containers only."""

    eval_now = (now or datetime.now(UTC)).astimezone(UTC)
    checked_at = eval_now.isoformat()

    if not target.required_containers:
        result = CheckResult(
            name="docker_containers",
            status=CheckStatus.UNKNOWN,
            reason="No required Docker containers are configured for this target.",
            checked_at=checked_at,
            evidence={"containers": []},
        )
        return result, {
            "status": ArtifactVerificationStatus.UNVERIFIED.value,
            "expected_image": target.expected_image,
            "require_artifact_identity": target.require_artifact_identity,
            "pipeline_proves_running_container": False,
            "note": (
                "A successful GitHub pipeline does not prove the running container "
                "contains the same build."
            ),
        }

    owns_client = client is None
    container_results: list[dict[str, Any]] = []
    container_statuses: list[CheckStatus] = []
    artifact_statuses: list[ArtifactVerificationStatus] = []
    artifact_details: list[dict[str, Any]] = []
    latest_timestamp: str | None = None

    try:
        docker_client = client if client is not None else DockerClient()
    except DockerError as error:
        result = CheckResult(
            name="docker_containers",
            status=CheckStatus.UNKNOWN,
            reason=f"Docker Engine unavailable: {error.public_message}",
            checked_at=checked_at,
            evidence={
                "error_code": error.code,
                "required_containers": list(target.required_containers),
            },
        )
        return result, {
            "status": ArtifactVerificationStatus.UNVERIFIED.value,
            "expected_image": target.expected_image,
            "require_artifact_identity": target.require_artifact_identity,
            "pipeline_proves_running_container": False,
            "note": (
                "A successful GitHub pipeline does not prove the running container "
                "contains the same build."
            ),
        }

    try:
        for container_name in target.required_containers:
            try:
                attrs = docker_client.inspect_container(container_name)
            except DockerContainerNotFoundError:
                container_statuses.append(CheckStatus.FAIL)
                container_results.append(
                    {
                        "name": container_name,
                        "status": CheckStatus.FAIL.value,
                        "reason": f"Required container '{container_name}' was not found.",
                    }
                )
                continue
            except DockerError as error:
                container_statuses.append(CheckStatus.UNKNOWN)
                container_results.append(
                    {
                        "name": container_name,
                        "status": CheckStatus.UNKNOWN.value,
                        "error_code": error.code,
                        "reason": f"Unable to inspect container '{container_name}': {error.public_message}",
                    }
                )
                continue

            if not isinstance(attrs, dict) or not isinstance(attrs.get("State"), dict):
                container_statuses.append(CheckStatus.UNKNOWN)
                container_results.append(
                    {
                        "name": container_name,
                        "status": CheckStatus.UNKNOWN.value,
                        "reason": f"Malformed inspection payload for container '{container_name}'.",
                    }
                )
                continue

            summary = summarize_container_inspection(attrs)
            raw_image_id = attrs.get("Image")
            image_id = (
                raw_image_id
                if isinstance(raw_image_id, str) and raw_image_id.startswith("sha256:")
                else None
            )

            started_at = summary.get("started_at")
            if isinstance(started_at, str) and started_at:
                latest_timestamp = started_at

            classification = summary.get("health_classification")
            if classification == HEALTH_HEALTHY:
                c_status = CheckStatus.PASS
                c_reason = summary.get("health_reason", "Container is healthy.")
            elif classification == HEALTH_UNHEALTHY:
                c_status = CheckStatus.FAIL
                c_reason = summary.get("health_reason", "Container is unhealthy.")
            else:
                c_status = CheckStatus.UNKNOWN
                c_reason = summary.get(
                    "health_reason", "Container health is inconclusive."
                )

            art_status, art_reason, art_meta = _evaluate_container_artifact(
                target, summary, image_id
            )
            artifact_statuses.append(art_status)
            artifact_details.append(art_meta)

            port_matched, port_reason = _verify_container_port_binding(
                attrs, health_target
            )

            if art_status == ArtifactVerificationStatus.MISMATCH:
                c_status = CheckStatus.FAIL
                c_reason = art_reason or "Container artifact identity mismatch."
            elif port_matched is False and c_status == CheckStatus.PASS:
                c_status = CheckStatus.FAIL
                c_reason = (
                    port_reason
                    or "Target container published ports do not match health target port."
                )
            elif (
                art_status == ArtifactVerificationStatus.UNVERIFIED
                and c_status == CheckStatus.PASS
            ):
                c_status = CheckStatus.UNKNOWN
                c_reason = (
                    art_reason or "Container artifact identity could not be verified."
                )

            container_statuses.append(c_status)
            container_results.append(
                {
                    "id": summary.get("id"),
                    "name": summary.get("name") or container_name,
                    "image": summary.get("image"),
                    "image_id": image_id,
                    "runtime_status": summary.get("status"),
                    "health_classification": classification,
                    "started_at": started_at,
                    "artifact_status": art_status.value,
                    "artifact_verification": art_meta,
                    "port_binding_verified": port_matched,
                    "status": c_status.value,
                    "reason": c_reason,
                }
            )
    finally:
        if owns_client:
            docker_client.close()

    if any(s == CheckStatus.FAIL for s in container_statuses):
        overall_status = CheckStatus.FAIL
        overall_reason = next(
            item["reason"]
            for item in container_results
            if item["status"] == CheckStatus.FAIL.value
        )
    elif any(s == CheckStatus.UNKNOWN for s in container_statuses):
        overall_status = CheckStatus.UNKNOWN
        overall_reason = next(
            item["reason"]
            for item in container_results
            if item["status"] == CheckStatus.UNKNOWN.value
        )
    else:
        overall_status = CheckStatus.PASS
        overall_reason = (
            "All required target Docker containers are running and healthy."
        )

    if any(s == ArtifactVerificationStatus.MISMATCH for s in artifact_statuses):
        overall_artifact = ArtifactVerificationStatus.MISMATCH
    elif any(s == ArtifactVerificationStatus.UNVERIFIED for s in artifact_statuses):
        overall_artifact = ArtifactVerificationStatus.UNVERIFIED
    elif artifact_statuses and all(
        s == ArtifactVerificationStatus.VERIFIED for s in artifact_statuses
    ):
        overall_artifact = ArtifactVerificationStatus.VERIFIED
    else:
        overall_artifact = ArtifactVerificationStatus.NOT_REQUIRED

    first_detail = artifact_details[0] if artifact_details else {}
    artifact_identity = {
        "status": overall_artifact.value,
        "expected_image": target.expected_image,
        "require_artifact_identity": target.require_artifact_identity,
        "verification_mode": first_detail.get("verification_mode", "none"),
        "immutable_digest_verified": (
            all(d.get("immutable_digest_verified") is True for d in artifact_details)
            if artifact_details
            else False
        ),
        "image_id_matched": first_detail.get("image_id_matched"),
        "tag_matched": first_detail.get("tag_matched"),
        "pipeline_proves_running_container": False,
        "note": (
            "A successful GitHub pipeline does not prove the running container "
            "contains the same build. Mutable tags do not establish immutable "
            "artifact identity; only an immutable @sha256: digest or verified "
            "local image ID identifies container contents."
        ),
    }

    check = CheckResult(
        name="docker_containers",
        status=overall_status,
        reason=overall_reason,
        checked_at=checked_at,
        evidence_timestamp=latest_timestamp,
        evidence={"containers": container_results},
    )
    return check, artifact_identity


def collect_http_health_evidence(
    health_target: HealthTargetConfig,
    *,
    client: HealthClient | None = None,
) -> CheckResult:
    """Collect HTTP health evidence for an operator-allowlisted health target."""

    owns_client = client is None
    hc = (
        client
        if client is not None
        else HealthClient(timeout_seconds=health_target.timeout_seconds)
    )
    try:
        probe = hc.check_target(health_target)
    finally:
        if owns_client:
            hc.close()

    return CheckResult(
        name="application_http_health",
        status=probe.status,
        reason=probe.reason,
        checked_at=probe.checked_at,
        evidence_timestamp=probe.checked_at,
        evidence=probe.to_dict(),
    )


def evaluate_readiness_policy(
    target: DeploymentTargetConfig,
    checks: dict[str, CheckResult],
    artifact_identity: dict[str, Any],
    *,
    evaluation_timestamp: str | None = None,
) -> ReadinessEvaluationResult:
    """Deterministically evaluate deployment readiness from collected check results.

    Truth-table policy:
    - Any FAIL -> BLOCKED (deployment_ready=False); FAIL takes precedence over UNKNOWN.
    - No FAIL and at least one UNKNOWN or missing check -> UNKNOWN (deployment_ready=False).
    - All required checks PASS -> READY (deployment_ready=True).
    """

    eval_ts = evaluation_timestamp or datetime.now(UTC).isoformat()

    normalized_checks: dict[str, CheckResult] = {}
    blocking_reasons: list[str] = []
    missing_or_inconclusive: list[str] = []
    recommended_next_steps: list[str] = []

    for name in REQUIRED_CHECK_NAMES:
        check = checks.get(name)
        if not isinstance(check, CheckResult):
            check = CheckResult(
                name=name,
                status=CheckStatus.UNKNOWN,
                reason=f"Required check '{name}' did not return valid evidence.",
                checked_at=eval_ts,
                evidence={},
            )
        normalized_checks[name] = check

        if check.status == CheckStatus.FAIL:
            blocking_reasons.append(f"{name}: {check.reason}")
        elif check.status == CheckStatus.UNKNOWN:
            missing_or_inconclusive.append(f"{name}: {check.reason}")

    if blocking_reasons:
        decision = ReadinessDecision.BLOCKED
        deployment_ready = False
        recommended_next_steps.append(
            "Resolve all blocking failures before promoting or relying on this candidate."
        )
        if normalized_checks["github_pipeline"].status == CheckStatus.FAIL:
            recommended_next_steps.append(
                "Inspect failed GitHub Actions jobs and steps with `analyze_github_pipeline`."
            )
        if normalized_checks["docker_containers"].status == CheckStatus.FAIL:
            recommended_next_steps.append(
                "Inspect target container runtime state and health with `inspect_docker_container`."
            )
        if normalized_checks["application_http_health"].status == CheckStatus.FAIL:
            recommended_next_steps.append(
                "Verify the application health endpoint and container logs before retrying."
            )
    elif missing_or_inconclusive:
        decision = ReadinessDecision.UNKNOWN
        deployment_ready = False
        recommended_next_steps.append(
            "Collect missing, incomplete, or fresh evidence before approving deployment."
        )
        if normalized_checks["github_pipeline"].status == CheckStatus.UNKNOWN:
            recommended_next_steps.append(
                "Confirm a recent completed GitHub Actions run exists for the target workflow and branch."
            )
        if normalized_checks["docker_containers"].status == CheckStatus.UNKNOWN:
            recommended_next_steps.append(
                "Wait for container health checks to finish starting or verify Docker Engine connectivity."
            )
        if normalized_checks["application_http_health"].status == CheckStatus.UNKNOWN:
            recommended_next_steps.append(
                "Verify the application is listening on the allowlisted loopback health endpoint."
            )
    else:
        decision = ReadinessDecision.READY
        deployment_ready = True
        recommended_next_steps.append(
            "All required checks passed; human operator may proceed with approved promotion workflow."
        )

    policy = {
        "gate_type": target.gate_type,
        "gate_scope_note": (
            "This is a running-candidate promotion gate: Docker and HTTP checks evaluate "
            "an already-running candidate, not an application that has never been deployed."
        ),
        "advisory_only": True,
        "fail_precedence_over_unknown": True,
        "freshness_policy": target.freshness_policy.to_dict(),
    }

    return ReadinessEvaluationResult(
        target=target.name,
        application=target.application,
        environment=target.environment,
        gate_type=target.gate_type,
        evaluation_timestamp=eval_ts,
        decision=decision,
        deployment_ready=deployment_ready,
        checks=normalized_checks,
        blocking_reasons=tuple(blocking_reasons),
        missing_or_inconclusive=tuple(missing_or_inconclusive),
        recommended_next_steps=tuple(recommended_next_steps),
        policy=policy,
        artifact_identity=artifact_identity,
    )

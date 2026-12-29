import json
import math
import os
import re
from dataclasses import dataclass, field
from typing import Any

from dotenv import load_dotenv

from devopspilot.clients.health_client import (
    validate_expected_status,
    validate_health_url,
    validate_timeout,
)
from devopspilot.exceptions import (
    ConfigurationError,
    HealthCheckTargetError,
    ReadinessTargetError,
)
from devopspilot.models.readiness import (
    DeploymentTargetConfig,
    FreshnessPolicy,
    HealthTargetConfig,
)

GITHUB_API_URL = "https://api.github.com"

OWNER_PATTERN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")

REPO_PATTERN = re.compile(r"[A-Za-z0-9_.-]{1,100}")

TARGET_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")

CONTAINER_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")

COMMIT_SHA_PATTERN = re.compile(r"[0-9a-fA-F]{7,40}")

DEFAULT_READINESS_MAX_AGE_SECONDS = 86400


@dataclass(frozen=True)
class GitHubConfig:
    """Validated GitHub API configuration."""

    token: str = field(repr=False)
    owner: str
    repo: str
    base_url: str = GITHUB_API_URL
    timeout: float = 10.0

    def __post_init__(self) -> None:
        """Validate configuration after initialization."""

        if not self.token.strip():
            raise ValueError("GITHUB_TOKEN is not configured.")

        if any(char.isspace() for char in self.token):
            raise ValueError("GITHUB_TOKEN contains invalid whitespace.")

        if not OWNER_PATTERN.fullmatch(self.owner):
            raise ValueError("Invalid GitHub owner name.")

        if not REPO_PATTERN.fullmatch(self.repo) or self.repo in {".", ".."}:
            raise ValueError("Invalid GitHub repository name.")

        if self.base_url != GITHUB_API_URL:
            raise ValueError("Only the official GitHub API URL is allowed.")

        if not math.isfinite(self.timeout) or not 0 < self.timeout <= 60:
            raise ValueError("Timeout must be greater than 0 and at most 60 seconds.")


def load_github_config() -> GitHubConfig:
    """Load and validate GitHub configuration."""

    load_dotenv(override=False)

    token = os.getenv("GITHUB_TOKEN", "").strip()
    owner = os.getenv("GITHUB_OWNER", "").strip()
    repo = os.getenv("GITHUB_REPO", "").strip()

    if not token:
        raise ValueError("GITHUB_TOKEN is not configured.")

    if not owner:
        raise ValueError("GITHUB_OWNER is not configured.")

    if not repo:
        raise ValueError("GITHUB_REPO is not configured.")

    return GitHubConfig(
        token=token,
        owner=owner,
        repo=repo,
    )


def _validate_target_name(name: Any, *, kind: str) -> str:
    if not isinstance(name, str) or not TARGET_NAME_PATTERN.fullmatch(name):
        if kind == "health":
            raise HealthCheckTargetError("Invalid health target name.")
        raise ReadinessTargetError("Invalid deployment target name.")
    return name


def _default_health_targets() -> dict[str, HealthTargetConfig]:
    return {
        "local-app": HealthTargetConfig(
            name="local-app",
            url="http://127.0.0.1:8080/health",
            expected_status=200,
            timeout_seconds=5.0,
        )
    }


def load_readiness_max_age_seconds() -> int:
    """Load and validate the default evidence freshness window in seconds."""

    load_dotenv(override=False)
    raw = os.getenv("DEVOPSPILOT_READINESS_MAX_AGE_SECONDS", "").strip()
    if not raw:
        return DEFAULT_READINESS_MAX_AGE_SECONDS
    try:
        value = int(raw)
    except ValueError as error:
        raise ConfigurationError(
            "DEVOPSPILOT_READINESS_MAX_AGE_SECONDS must be a positive integer."
        ) from error
    if value <= 0:
        raise ConfigurationError(
            "DEVOPSPILOT_READINESS_MAX_AGE_SECONDS must be a positive integer."
        )
    return value


def load_health_targets() -> dict[str, HealthTargetConfig]:
    """Load and validate operator-configured HTTP health targets."""

    load_dotenv(override=False)
    raw_json = os.getenv("DEVOPSPILOT_HEALTH_TARGETS_JSON", "").strip()
    if not raw_json:
        return _default_health_targets()

    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError as error:
        raise ConfigurationError(
            "DEVOPSPILOT_HEALTH_TARGETS_JSON is not valid JSON."
        ) from error

    if not isinstance(parsed, dict) or not parsed:
        raise ConfigurationError(
            "DEVOPSPILOT_HEALTH_TARGETS_JSON must be a non-empty JSON object."
        )

    targets: dict[str, HealthTargetConfig] = {}
    for name, entry in parsed.items():
        if not isinstance(name, str) or not TARGET_NAME_PATTERN.fullmatch(name):
            raise ConfigurationError(f"Invalid health target name: {name!r}")
        if not isinstance(entry, dict):
            raise ConfigurationError(
                f"Health target '{name}' configuration must be an object."
            )

        url = entry.get("url")
        expected_status = entry.get("expected_status", 200)
        timeout_seconds = entry.get("timeout_seconds", 5.0)

        try:
            validated_url = validate_health_url(url)
            validated_status = validate_expected_status(expected_status)
            validated_timeout = validate_timeout(timeout_seconds)
        except ValueError as error:
            raise ConfigurationError(
                f"Invalid configuration for health target '{name}'."
            ) from error

        targets[name] = HealthTargetConfig(
            name=name,
            url=validated_url,
            expected_status=validated_status,
            timeout_seconds=validated_timeout,
        )

    return targets


def get_health_target(target_name: str) -> HealthTargetConfig:
    """Resolve an operator-configured health target by name."""

    name = _validate_target_name(target_name, kind="health")
    targets = load_health_targets()
    if name not in targets:
        raise HealthCheckTargetError(
            f"Health target '{name}' is not configured in operator allowlist."
        )
    return targets[name]


def _default_deployment_targets(
    default_max_age: int,
) -> dict[str, DeploymentTargetConfig]:
    owner = os.getenv("GITHUB_OWNER", "").strip() or None
    repo = os.getenv("GITHUB_REPO", "").strip() or None
    return {
        "devopspilot-local": DeploymentTargetConfig(
            name="devopspilot-local",
            application="devopspilot",
            environment="development",
            github_owner=owner,
            github_repo=repo,
            github_workflow="Demo CI",
            github_branch="main",
            required_containers=("devopspilot-healthy",),
            health_target="local-app",
            freshness_policy=FreshnessPolicy(max_age_seconds=default_max_age),
        )
    }


def load_deployment_targets() -> dict[str, DeploymentTargetConfig]:
    """Load and validate operator-configured deployment readiness targets."""

    load_dotenv(override=False)
    default_max_age = load_readiness_max_age_seconds()
    health_targets = load_health_targets()

    raw_json = os.getenv("DEVOPSPILOT_DEPLOYMENT_TARGETS_JSON", "").strip()
    if not raw_json:
        return _default_deployment_targets(default_max_age)

    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError as error:
        raise ConfigurationError(
            "DEVOPSPILOT_DEPLOYMENT_TARGETS_JSON is not valid JSON."
        ) from error

    if not isinstance(parsed, dict) or not parsed:
        raise ConfigurationError(
            "DEVOPSPILOT_DEPLOYMENT_TARGETS_JSON must be a non-empty JSON object."
        )

    targets: dict[str, DeploymentTargetConfig] = {}
    for name, entry in parsed.items():
        if not isinstance(name, str) or not TARGET_NAME_PATTERN.fullmatch(name):
            raise ConfigurationError(f"Invalid deployment target name: {name!r}")
        if not isinstance(entry, dict):
            raise ConfigurationError(
                f"Deployment target '{name}' configuration must be an object."
            )

        application = entry.get("application", name)
        environment = entry.get("environment", "development")
        if (
            not isinstance(application, str)
            or not application.strip()
            or not isinstance(environment, str)
            or not environment.strip()
        ):
            raise ConfigurationError(
                f"Target '{name}' must have non-empty application and environment."
            )

        containers = entry.get("required_containers")
        if (
            not isinstance(containers, list)
            or not containers
            or not all(
                isinstance(c, str) and CONTAINER_NAME_PATTERN.fullmatch(c)
                for c in containers
            )
        ):
            raise ConfigurationError(
                f"Target '{name}' must define valid required_containers."
            )

        health_target = entry.get("health_target")
        if not isinstance(health_target, str) or health_target not in health_targets:
            raise ConfigurationError(
                f"Target '{name}' references unknown health_target '{health_target}'."
            )

        github_owner = entry.get("github_owner")
        github_repo = entry.get("github_repo")
        if github_owner is not None and (
            not isinstance(github_owner, str)
            or not OWNER_PATTERN.fullmatch(github_owner)
        ):
            raise ConfigurationError(f"Target '{name}' has invalid github_owner.")
        if github_repo is not None and (
            not isinstance(github_repo, str)
            or not REPO_PATTERN.fullmatch(github_repo)
            or github_repo in {".", ".."}
        ):
            raise ConfigurationError(f"Target '{name}' has invalid github_repo.")

        github_workflow = entry.get("github_workflow")
        if github_workflow is not None and (
            not isinstance(github_workflow, str) or not github_workflow.strip()
        ):
            raise ConfigurationError(f"Target '{name}' has invalid github_workflow.")

        github_branch = entry.get("github_branch")
        if github_branch is not None and (
            not isinstance(github_branch, str) or not github_branch.strip()
        ):
            raise ConfigurationError(f"Target '{name}' has invalid github_branch.")

        expected_commit_sha = entry.get("expected_commit_sha")
        if expected_commit_sha is not None and (
            not isinstance(expected_commit_sha, str)
            or not COMMIT_SHA_PATTERN.fullmatch(expected_commit_sha)
        ):
            raise ConfigurationError(
                f"Target '{name}' has invalid expected_commit_sha."
            )

        expected_image = entry.get("expected_image")
        if expected_image is not None and (
            not isinstance(expected_image, str) or not expected_image.strip()
        ):
            raise ConfigurationError(f"Target '{name}' has invalid expected_image.")

        require_artifact_identity = entry.get("require_artifact_identity", False)
        if type(require_artifact_identity) is not bool:
            raise ConfigurationError(
                f"Target '{name}' require_artifact_identity must be a boolean."
            )

        max_age = entry.get("freshness_max_age_seconds", default_max_age)
        try:
            freshness_policy = FreshnessPolicy(max_age_seconds=max_age)
        except ValueError as error:
            raise ConfigurationError(
                f"Target '{name}' has invalid freshness_max_age_seconds."
            ) from error

        targets[name] = DeploymentTargetConfig(
            name=name,
            application=application.strip(),
            environment=environment.strip(),
            github_owner=github_owner,
            github_repo=github_repo,
            github_workflow=github_workflow.strip() if github_workflow else None,
            github_branch=github_branch.strip() if github_branch else None,
            expected_commit_sha=expected_commit_sha,
            required_containers=tuple(containers),
            expected_image=expected_image.strip() if expected_image else None,
            require_artifact_identity=require_artifact_identity,
            health_target=health_target,
            freshness_policy=freshness_policy,
        )

    return targets


def get_deployment_target(target_name: str) -> DeploymentTargetConfig:
    """Resolve an operator-configured deployment target by name."""

    name = _validate_target_name(target_name, kind="readiness")
    targets = load_deployment_targets()
    if name not in targets:
        raise ReadinessTargetError(f"Deployment target '{name}' is not configured.")
    return targets[name]

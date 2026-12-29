class DevOpsPilotError(Exception):
    """Base exception for DevOpsPilot."""

    code = "INTERNAL_ERROR"
    retryable = False
    public_message = "An unexpected application error occurred."

    def to_dict(self) -> dict:
        """Return a sanitized, structured error."""
        return {
            "error": {
                "code": self.code,
                "message": self.public_message,
                "retryable": self.retryable,
            }
        }


class InputValidationError(DevOpsPilotError, ValueError):
    """Invalid tool input."""

    code = "INVALID_INPUT"
    public_message = "Invalid tool parameters."


class ConfigurationError(DevOpsPilotError, ValueError):
    """Invalid application configuration."""

    code = "CONFIGURATION_ERROR"
    public_message = "GitHub configuration is missing or invalid."


class GitHubAPIError(DevOpsPilotError):
    """Base exception for GitHub API failures."""

    code = "API_ERROR"
    public_message = "An unexpected GitHub API error occurred."


class GitHubAuthenticationError(GitHubAPIError):
    """GitHub authentication failure."""

    code = "AUTHENTICATION_ERROR"
    public_message = "GitHub authentication failed."


class GitHubPermissionError(GitHubAPIError):
    """Insufficient GitHub permissions."""

    code = "PERMISSION_ERROR"
    public_message = "GitHub denied access to this resource."


class GitHubNotFoundError(GitHubAPIError):
    """GitHub resource not found."""

    code = "NOT_FOUND"
    public_message = "GitHub resource not found or inaccessible."


class GitHubRateLimitError(GitHubAPIError):
    """GitHub API rate limit exceeded."""

    code = "RATE_LIMIT_ERROR"
    retryable = True
    public_message = "GitHub API rate limit exceeded."

    def __init__(
        self,
        message: str = "GitHub API rate limit exceeded.",
        *,
        retry_after_seconds: int = 60,
        rate_limit_type: str = "unknown",
        rate_limit: dict | None = None,
    ) -> None:
        super().__init__(message)

        self.retry_after_seconds = max(1, retry_after_seconds)
        self.rate_limit_type = rate_limit_type
        self.rate_limit = rate_limit

    def to_dict(self) -> dict:
        response = super().to_dict()

        response["error"].update(
            {
                "retry_after_seconds": self.retry_after_seconds,
                "rate_limit_type": self.rate_limit_type,
                "rate_limit": self.rate_limit,
            }
        )

        return response


class GitHubConnectionError(GitHubAPIError):
    """GitHub connection failure."""

    code = "CONNECTION_ERROR"
    retryable = True
    public_message = "Unable to connect to GitHub."


class DockerError(DevOpsPilotError):
    """Base exception for Docker Engine failures."""

    code = "DOCKER_ERROR"
    public_message = "An unexpected Docker Engine error occurred."


class DockerConnectionError(DockerError):
    """Docker Engine connection failure."""

    code = "DOCKER_CONNECTION_ERROR"
    retryable = True
    public_message = "Unable to connect to the local Docker Engine."


class DockerPermissionError(DockerError):
    """Insufficient permissions for Docker Engine access."""

    code = "DOCKER_PERMISSION_ERROR"
    public_message = "Permission denied when accessing Docker Engine."


class DockerContainerNotFoundError(DockerError):
    """Requested Docker container was not found."""

    code = "DOCKER_CONTAINER_NOT_FOUND"
    public_message = "Docker container not found."


class DockerInvalidStateError(DockerError):
    """Docker container is in an invalid state for the requested operation."""

    code = "DOCKER_INVALID_STATE"
    public_message = "Docker container is not in a valid state for this operation."


class DockerEndpointError(DockerError):
    """Unsupported or remote Docker endpoint rejected."""

    code = "DOCKER_ENDPOINT_ERROR"
    public_message = "Remote or unsupported Docker endpoints are not allowed."


class HealthCheckError(DevOpsPilotError):
    """Base exception for application HTTP health check failures."""

    code = "HEALTH_CHECK_ERROR"
    public_message = "Application health check failed."


class HealthCheckTargetError(HealthCheckError, ValueError):
    """Invalid or unauthorized HTTP health check target."""

    code = "HEALTH_CHECK_TARGET_ERROR"
    public_message = "Health check target is missing, invalid, or not allowlisted."


class ReadinessTargetError(DevOpsPilotError, ValueError):
    """Invalid or unknown deployment readiness target."""

    code = "READINESS_TARGET_ERROR"
    public_message = "Deployment readiness target is missing or invalid."

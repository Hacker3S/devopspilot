import math
import re
import time
from typing import Any, Self

import httpx

from devopspilot.config import GITHUB_API_URL, GitHubConfig
from devopspilot.exceptions import (
    GitHubAPIError,
    GitHubAuthenticationError,
    GitHubConnectionError,
    GitHubNotFoundError,
    GitHubPermissionError,
    GitHubRateLimitError,
    InputValidationError,
)
from devopspilot.models.rate_limit import RateLimitInfo

ALLOWED_ENDPOINTS = re.compile(
    r"/(?:"
    r"user"
    r"|repos/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+"
    r"(?:"
    r"/actions/workflows"
    r"|/actions/runs"
    r"|/actions/runs/[1-9][0-9]*"
    r"|/actions/runs/[1-9][0-9]*/jobs"
    r"|/actions/jobs/[1-9][0-9]*"
    r")?"
    r")"
)


class GitHubClient:
    """Reusable read-only GitHub REST API client."""

    def __init__(
        self,
        config: GitHubConfig,
        *,
        transport: httpx.MockTransport | None = None,
    ) -> None:
        """Initialize a secure, read-only GitHub client."""

        self.config = config
        self.rate_limit = RateLimitInfo()
        self._blocked_until = 0.0
        self._rate_limit_type = "unknown"

        self.client = httpx.Client(
            base_url=GITHUB_API_URL,
            timeout=config.timeout,
            headers={
                "Authorization": f"Bearer {config.token}",
                "Accept": "application/vnd.github+json",
            },
            verify=True,
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        )

    @staticmethod
    def _validate_endpoint(endpoint: str) -> None:
        """Reject unauthorized or malformed API paths."""

        if not ALLOWED_ENDPOINTS.fullmatch(endpoint):
            raise InputValidationError("Unauthorized or invalid GitHub API endpoint.")

        if any(part in {".", ".."} for part in endpoint.split("/")):
            raise InputValidationError("Invalid GitHub API path.")

    def _get(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute an authenticated GET request."""

        self._validate_endpoint(endpoint)

        # Prevent requests during an active cooldown.
        remaining_wait = self._blocked_until - time.monotonic()

        if remaining_wait > 0:
            raise GitHubRateLimitError(
                retry_after_seconds=math.ceil(remaining_wait),
                rate_limit_type=self._rate_limit_type,
                rate_limit=self.rate_limit.to_dict(),
            )

        # Execute the HTTP request.
        try:
            response = self.client.get(
                endpoint,
                params=params,
            )

        except httpx.RequestError as error:
            raise GitHubConnectionError("Unable to connect to GitHub.") from error

        # Capture rate-limit metadata from the response.
        self.rate_limit = RateLimitInfo.from_headers(response.headers)

        # Reject unexpected redirects.
        if 300 <= response.status_code < 400:
            raise GitHubAPIError("Unexpected redirect from GitHub API.")

        # Handle authentication errors.
        if response.status_code == 401:
            raise GitHubAuthenticationError("GitHub authentication failed.")

        # Detect secondary rate-limit responses.
        secondary_limit = False

        if response.status_code in (403, 429):
            try:
                error_body = response.json()

                if isinstance(error_body, dict):
                    message = str(error_body.get("message", "")).lower()

                    secondary_limit = (
                        "secondary rate limit" in message
                        or "abuse detection" in message
                    )

            except ValueError:
                pass

        # Detect primary, secondary, and unknown rate limits.
        is_rate_limited = response.status_code == 429 or (
            response.status_code == 403
            and (
                self.rate_limit.exhausted
                or "Retry-After" in response.headers
                or secondary_limit
            )
        )

        if is_rate_limited:
            if self.rate_limit.exhausted:
                self._rate_limit_type = "primary"

            elif secondary_limit:
                self._rate_limit_type = "secondary"

            else:
                self._rate_limit_type = "unknown"

            retry_delay = self.rate_limit.recommended_retry_delay()

            self._blocked_until = time.monotonic() + retry_delay

            raise GitHubRateLimitError(
                retry_after_seconds=retry_delay,
                rate_limit_type=self._rate_limit_type,
                rate_limit=self.rate_limit.to_dict(),
            )

        # Handle ordinary permission errors.
        if response.status_code == 403:
            raise GitHubPermissionError("GitHub denied access to this resource.")

        # Handle missing or inaccessible resources.
        if response.status_code == 404:
            raise GitHubNotFoundError("GitHub resource not found or inaccessible.")

        # Handle all remaining HTTP errors.
        try:
            response.raise_for_status()

        except httpx.HTTPStatusError as error:
            raise GitHubAPIError(
                f"GitHub API returned HTTP {response.status_code}."
            ) from error

        # Parse the JSON response.
        try:
            data = response.json()

        except ValueError as error:
            raise GitHubAPIError("GitHub returned an invalid JSON response.") from error

        # Validate the response format.
        if not isinstance(data, dict):
            raise GitHubAPIError("Unexpected GitHub response format.")

        return data

    def get_authenticated_user(self) -> dict[str, Any]:
        """Retrieve the authenticated GitHub user."""

        return self._get("/user")

    def get_repository(self) -> dict[str, Any]:
        """Retrieve configured repository information."""

        endpoint = f"/repos/{self.config.owner}/{self.config.repo}"

        return self._get(endpoint)

    def list_workflows(
        self,
        limit: int = 10,
    ) -> dict[str, Any]:
        """Retrieve repository workflows."""

        if not 1 <= limit <= 100:
            raise InputValidationError("Limit must be between 1 and 100.")

        endpoint = f"/repos/{self.config.owner}/{self.config.repo}/actions/workflows"

        return self._get(
            endpoint,
            params={"per_page": limit},
        )

    def list_workflow_runs(
        self,
        limit: int = 10,
        branch: str | None = None,
    ) -> dict[str, Any]:
        """Retrieve recent workflow runs."""

        if not 1 <= limit <= 100:
            raise InputValidationError("Limit must be between 1 and 100.")

        endpoint = f"/repos/{self.config.owner}/{self.config.repo}/actions/runs"

        params: dict[str, Any] = {
            "per_page": limit,
        }

        if branch:
            params["branch"] = branch

        return self._get(
            endpoint,
            params=params,
        )

    def get_workflow_run(
        self,
        run_id: int,
    ) -> dict[str, Any]:
        """Retrieve a specific workflow run."""

        if run_id <= 0:
            raise InputValidationError("Run ID must be greater than zero.")

        endpoint = (
            f"/repos/{self.config.owner}/{self.config.repo}/actions/runs/{run_id}"
        )

        return self._get(endpoint)

    def list_workflow_jobs(
        self,
        run_id: int,
        limit: int = 100,
    ) -> dict[str, Any]:
        """Retrieve jobs belonging to a workflow run."""

        if run_id <= 0:
            raise InputValidationError("Run ID must be greater than zero.")

        if not 1 <= limit <= 100:
            raise InputValidationError("Limit must be between 1 and 100.")

        endpoint = (
            f"/repos/{self.config.owner}/{self.config.repo}/actions/runs/{run_id}/jobs"
        )

        return self._get(
            endpoint,
            params={
                "per_page": limit,
                "filter": "latest",
            },
        )

    def get_workflow_job(
        self,
        job_id: int,
    ) -> dict[str, Any]:
        """Retrieve details of a specific workflow job."""

        if job_id <= 0:
            raise InputValidationError("Job ID must be greater than zero.")

        endpoint = (
            f"/repos/{self.config.owner}/{self.config.repo}/actions/jobs/{job_id}"
        )

        return self._get(endpoint)

    def close(self) -> None:
        """Close the HTTP client."""

        self.client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ) -> None:
        self.close()

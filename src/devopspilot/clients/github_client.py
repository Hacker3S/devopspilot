from typing import Any

import httpx

from devopspilot.config import GitHubConfig
from devopspilot.exceptions import (
    GitHubAPIError,
    GitHubAuthenticationError,
    GitHubConnectionError,
    GitHubNotFoundError,
    GitHubPermissionError,
    GitHubRateLimitError,
)


class GitHubClient:
    """Reusable read-only GitHub REST API client."""

    def __init__(self, config: GitHubConfig) -> None:
        self.config = config

        self.client = httpx.Client(
            base_url=config.base_url,
            timeout=config.timeout,
            headers={
                "Authorization": f"Bearer {config.token}",
                "Accept": "application/vnd.github+json",
            },
        )

    def _get(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute an authenticated GET request."""

        try:
            response = self.client.get(
                endpoint,
                params=params,
            )

        except httpx.RequestError as error:
            raise GitHubConnectionError("Unable to connect to GitHub.") from error

        if response.status_code == 401:
            raise GitHubAuthenticationError("GitHub authentication failed.")

        if response.status_code == 429 or (
            response.status_code == 403
            and (
                response.headers.get("X-RateLimit-Remaining") == "0"
                or "Retry-After" in response.headers
            )
        ):
            raise GitHubRateLimitError("GitHub API rate limit exceeded.")

        if response.status_code == 403:
            raise GitHubPermissionError("GitHub denied access to this resource.")

        if response.status_code == 404:
            raise GitHubNotFoundError("GitHub resource not found or inaccessible.")

        try:
            response.raise_for_status()

        except httpx.HTTPStatusError as error:
            raise GitHubAPIError(
                f"GitHub API returned HTTP {response.status_code}."
            ) from error

        try:
            data = response.json()

        except ValueError as error:
            raise GitHubAPIError("GitHub returned an invalid JSON response.") from error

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
            raise ValueError("Limit must be between 1 and 100.")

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
            raise ValueError("Limit must be between 1 and 100.")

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
            raise ValueError("Run ID must be greater than zero.")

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
            raise ValueError("Run ID must be greater than zero.")

        if not 1 <= limit <= 100:
            raise ValueError("Limit must be between 1 and 100.")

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
            raise ValueError("Job ID must be greater than zero.")

        endpoint = (
            f"/repos/{self.config.owner}/{self.config.repo}/actions/jobs/{job_id}"
        )

        return self._get(endpoint)

    def close(self) -> None:
        """Close the HTTP client."""

        self.client.close()

    def __enter__(self) -> "GitHubClient":
        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ) -> None:
        self.close()

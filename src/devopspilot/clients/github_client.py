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
from devopspilot.models.pagination import (
    PaginationConfig,
    PaginationInfo,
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
    """Secure, read-only GitHub REST API client."""

    def __init__(
        self,
        config: GitHubConfig,
        *,
        transport: httpx.MockTransport | None = None,
    ) -> None:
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
        if not ALLOWED_ENDPOINTS.fullmatch(endpoint):
            raise InputValidationError("Unauthorized or invalid GitHub API endpoint.")

        if any(part in {".", ".."} for part in endpoint.split("/")):
            raise InputValidationError("Invalid GitHub API path.")

    def _get(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._validate_endpoint(endpoint)

        remaining_wait = self._blocked_until - time.monotonic()

        if remaining_wait > 0:
            raise GitHubRateLimitError(
                retry_after_seconds=math.ceil(remaining_wait),
                rate_limit_type=self._rate_limit_type,
                rate_limit=self.rate_limit.to_dict(),
            )

        try:
            response = self.client.get(
                endpoint,
                params=params,
            )

        except httpx.RequestError as error:
            raise GitHubConnectionError("Unable to connect to GitHub.") from error

        self.rate_limit = RateLimitInfo.from_headers(response.headers)

        if 300 <= response.status_code < 400:
            raise GitHubAPIError("Unexpected redirect from GitHub API.")

        if response.status_code == 401:
            raise GitHubAuthenticationError("GitHub authentication failed.")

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

    def _paginate(
        self,
        endpoint: str,
        collection_key: str,
        pagination: PaginationConfig,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Retrieve a bounded collection using controlled page numbers."""

        self._validate_endpoint(endpoint)

        records: list[dict[str, Any]] = []
        seen_ids: set[int] = set()

        total_count: int | None = None
        pages_fetched = 0
        duplicate_count = 0
        consistent = True

        for page in range(1, pagination.max_pages + 1):
            query = {
                **(params or {}),
                "per_page": pagination.page_size,
                "page": page,
            }

            response = self._get(
                endpoint,
                params=query,
            )

            pages_fetched += 1

            reported_total = response.get("total_count")

            if type(reported_total) is not int or reported_total < 0:
                raise GitHubAPIError("Invalid collection total from GitHub.")

            if total_count is None:
                total_count = reported_total

            elif total_count != reported_total:
                consistent = False
                total_count = max(total_count, reported_total)

            items = response.get(collection_key)

            if not isinstance(items, list):
                raise GitHubAPIError("Invalid paginated collection from GitHub.")

            if len(items) > pagination.page_size:
                raise GitHubAPIError(
                    "GitHub response exceeded the requested page size."
                )

            for item in items:
                if not isinstance(item, dict):
                    raise GitHubAPIError("Invalid collection record.")

                item_id = item.get("id")

                if type(item_id) is not int or item_id <= 0:
                    raise GitHubAPIError("Invalid collection record ID.")

                if item_id in seen_ids:
                    duplicate_count += 1
                    continue

                seen_ids.add(item_id)
                records.append(item)

            if len(records) > total_count:
                consistent = False

            if len(records) >= total_count:
                break

            if len(items) < pagination.page_size:
                consistent = False
                break

        limit_reached = (
            pages_fetched == pagination.max_pages
            and total_count is not None
            and len(records) < total_count
        )

        info = PaginationInfo(
            total_count=total_count,
            returned_count=len(records),
            pages_fetched=pages_fetched,
            page_size=pagination.page_size,
            max_pages=pagination.max_pages,
            duplicate_count=duplicate_count,
            limit_reached=limit_reached,
            consistent=consistent,
        )

        return {
            "total_count": total_count,
            collection_key: records,
            "pagination": info.to_dict(),
        }

    def get_authenticated_user(self) -> dict[str, Any]:
        return self._get("/user")

    def get_repository(self) -> dict[str, Any]:
        endpoint = f"/repos/{self.config.owner}/{self.config.repo}"

        return self._get(endpoint)

    def list_workflows(
        self,
        limit: int = 10,
    ) -> dict[str, Any]:
        if type(limit) is not int or not 1 <= limit <= 100:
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
        if type(limit) is not int or not 1 <= limit <= 100:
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
        if type(run_id) is not int or run_id <= 0:
            raise InputValidationError("Run ID must be greater than zero.")

        endpoint = (
            f"/repos/{self.config.owner}/{self.config.repo}/actions/runs/{run_id}"
        )

        return self._get(endpoint)

    def list_workflow_jobs(
        self,
        run_id: int,
        limit: int = 100,
        *,
        max_pages: int = 10,
    ) -> dict[str, Any]:
        """Retrieve workflow jobs using bounded pagination."""

        if type(run_id) is not int or run_id <= 0:
            raise InputValidationError("Run ID must be greater than zero.")

        pagination = PaginationConfig(
            page_size=limit,
            max_pages=max_pages,
        )

        endpoint = (
            f"/repos/{self.config.owner}/{self.config.repo}/actions/runs/{run_id}/jobs"
        )

        return self._paginate(
            endpoint=endpoint,
            collection_key="jobs",
            pagination=pagination,
            params={"filter": "latest"},
        )

    def get_workflow_job(
        self,
        job_id: int,
    ) -> dict[str, Any]:
        if type(job_id) is not int or job_id <= 0:
            raise InputValidationError("Job ID must be greater than zero.")

        endpoint = (
            f"/repos/{self.config.owner}/{self.config.repo}/actions/jobs/{job_id}"
        )

        return self._get(endpoint)

    def close(self) -> None:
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

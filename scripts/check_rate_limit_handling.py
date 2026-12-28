from datetime import UTC, datetime, timedelta

import httpx

from devopspilot.clients.github_client import GitHubClient
from devopspilot.config import GitHubConfig
from devopspilot.error_handler import build_mcp_error
from devopspilot.exceptions import (
    GitHubPermissionError,
    GitHubRateLimitError,
)
from devopspilot.models.rate_limit import RateLimitInfo


def main() -> None:
    now = datetime.now(UTC)

    reset = int((now + timedelta(seconds=120)).timestamp())

    primary = RateLimitInfo(
        remaining=0,
        reset_timestamp=reset,
    )

    assert 120 <= primary.recommended_retry_delay(now) <= 121

    print("[PASS] Primary rate-limit retry delay")

    secondary = RateLimitInfo(
        remaining=100,
        retry_after=45,
    )

    assert secondary.recommended_retry_delay(now) == 45

    print("[PASS] Retry-After guidance")

    combined = RateLimitInfo(
        remaining=0,
        reset_timestamp=reset,
        retry_after=180,
    )

    assert combined.recommended_retry_delay(now) == 180

    print("[PASS] Longest applicable delay")

    assert RateLimitInfo().recommended_retry_delay() == 60

    print("[PASS] Missing-header fallback")

    config = GitHubConfig(
        token="dummy-test-token",
        owner="test-owner",
        repo="test-repo",
    )

    test_cases = [
        (
            "Primary rate limit",
            403,
            {
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": str(reset),
            },
            "API rate limit exceeded",
            "primary",
        ),
        (
            "Secondary rate limit",
            403,
            {"X-RateLimit-Remaining": "100"},
            "You have exceeded a secondary rate limit.",
            "secondary",
        ),
        (
            "HTTP 429",
            429,
            {"Retry-After": "30"},
            "Too many requests",
            "unknown",
        ),
    ]

    for name, status, headers, message, expected_type in test_cases:
        calls = []

        def handler(
            request: httpx.Request,
            calls: list[httpx.Request] = calls,
            status: int = status,
            headers: dict[str, str] = headers,
            message: str = message,
        ) -> httpx.Response:
            calls.append(request)

            return httpx.Response(
                status,
                headers=headers,
                json={"message": message},
            )

        transport = httpx.MockTransport(handler)

        with GitHubClient(
            config,
            transport=transport,
        ) as client:
            try:
                client.get_repository()

            except GitHubRateLimitError as error:
                assert error.rate_limit_type == expected_type
                assert error.retry_after_seconds > 0

                result = build_mcp_error(error)

                assert result.is_error is True

                details = result.structured_content["error"]

                assert details["code"] == "RATE_LIMIT_ERROR"
                assert details["retryable"] is True
                assert details["retry_after_seconds"] > 0

                assert "dummy-test-token" not in (result.model_dump_json())

            else:
                raise AssertionError("Expected a rate-limit exception.")

            print(f"[PASS] {name} detection and MCP response")

            try:
                client.get_repository()

            except GitHubRateLimitError:
                assert len(calls) == 1

            else:
                raise AssertionError("Expected cooldown protection.")

            print(f"[PASS] {name} cooldown protection")

    def permission_handler(
        request: httpx.Request,
    ) -> httpx.Response:
        return httpx.Response(
            403,
            headers={"X-RateLimit-Remaining": "100"},
            json={"message": "Resource not accessible"},
        )

    with GitHubClient(
        config,
        transport=httpx.MockTransport(permission_handler),
    ) as client:
        try:
            client.get_repository()

        except GitHubPermissionError:
            print("[PASS] Ordinary permission error preserved")

        else:
            raise AssertionError("Expected a permission exception.")

    print("\nAll rate-limit handling checks passed.")


if __name__ == "__main__":
    main()

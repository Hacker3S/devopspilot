import json

from devopspilot.error_handler import build_mcp_error
from devopspilot.exceptions import (
    ConfigurationError,
    GitHubAuthenticationError,
    GitHubConnectionError,
    GitHubRateLimitError,
    InputValidationError,
)


def main() -> None:
    secret = "dummy-sensitive-value"

    test_cases = [
        (
            InputValidationError(secret),
            "INVALID_INPUT",
            False,
        ),
        (
            ConfigurationError(secret),
            "CONFIGURATION_ERROR",
            False,
        ),
        (
            GitHubAuthenticationError(secret),
            "AUTHENTICATION_ERROR",
            False,
        ),
        (
            GitHubConnectionError(secret),
            "CONNECTION_ERROR",
            True,
        ),
        (
            GitHubRateLimitError(secret),
            "RATE_LIMIT_ERROR",
            True,
        ),
        (
            RuntimeError(secret),
            "INTERNAL_ERROR",
            False,
        ),
    ]

    for error, code, retryable in test_cases:
        result = build_mcp_error(error)

        assert result.is_error is True
        assert result.structured_content is not None

        details = result.structured_content["error"]

        assert details["code"] == code
        assert details["retryable"] is retryable

        text_response = json.loads(result.content[0].text)

        assert text_response == result.structured_content

        serialized = result.model_dump_json(by_alias=True)

        assert secret not in serialized
        assert json.loads(serialized)["isError"] is True

        print(f"[PASS] {code}")

    print("\nAll MCP error response checks passed.")

    example = build_mcp_error(GitHubAuthenticationError())

    print(
        example.model_dump_json(
            by_alias=True,
            exclude_none=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

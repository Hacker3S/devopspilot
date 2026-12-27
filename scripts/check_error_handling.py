from devopspilot.error_handler import build_error_response
from devopspilot.exceptions import (
    ConfigurationError,
    GitHubAPIError,
    GitHubAuthenticationError,
    GitHubConnectionError,
    GitHubNotFoundError,
    GitHubPermissionError,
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
            GitHubPermissionError(secret),
            "PERMISSION_ERROR",
            False,
        ),
        (
            GitHubNotFoundError(secret),
            "NOT_FOUND",
            False,
        ),
        (
            GitHubRateLimitError(secret),
            "RATE_LIMIT_ERROR",
            True,
        ),
        (
            GitHubConnectionError(secret),
            "CONNECTION_ERROR",
            True,
        ),
        (
            GitHubAPIError(secret),
            "API_ERROR",
            False,
        ),
        (
            ValueError(secret),
            "INVALID_INPUT",
            False,
        ),
        (
            RuntimeError(secret),
            "INTERNAL_ERROR",
            False,
        ),
    ]

    for error, expected_code, retryable in test_cases:
        response = build_error_response(error)

        details = response["error"]

        assert details["code"] == expected_code
        assert details["retryable"] is retryable
        assert secret not in str(response)
        assert details["message"]

        print(f"[PASS] {expected_code}")

    assert isinstance(
        ConfigurationError(),
        ValueError,
    )

    assert isinstance(
        InputValidationError(),
        ValueError,
    )

    print("[PASS] Backward compatibility")

    print("\nAll structured error checks passed.")


if __name__ == "__main__":
    main()

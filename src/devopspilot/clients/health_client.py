import ipaddress
import math
import time
from datetime import UTC, datetime
from typing import Self
from urllib.parse import urlsplit

import httpx

from devopspilot.exceptions import HealthCheckTargetError, InputValidationError
from devopspilot.models.readiness import (
    CheckStatus,
    HealthTargetConfig,
    HttpHealthCheckResult,
)

ALLOWED_SCHEMES = frozenset({"http", "https"})
DEFAULT_ALLOWED_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1"})
MAX_TIMEOUT_SECONDS = 30.0


def validate_health_url(
    url: str,
    *,
    allowed_hosts: frozenset[str] = DEFAULT_ALLOWED_LOOPBACK_HOSTS,
) -> str:
    """Validate an application health URL against strict SSRF and loopback rules.

    Policy:
    - Only http and https schemes are permitted.
    - Embedded credentials (username/password), '@' in netloc, and fragments are rejected.
    - Only literal IP addresses in ``allowed_hosts`` (default: 127.0.0.1, ::1) are permitted;
      hostnames (including DNS-resolvable names and cloud metadata endpoints) are rejected
      to prevent DNS rebinding and SSRF.
    """

    if not isinstance(url, str) or not url.strip() or url != url.strip():
        raise HealthCheckTargetError("Health check URL must be a non-empty string.")

    if any(ch.isspace() for ch in url):
        raise HealthCheckTargetError("Health check URL must not contain whitespace.")

    parsed = urlsplit(url)

    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise HealthCheckTargetError("Only http and https health URLs are permitted.")

    if (
        parsed.username is not None
        or parsed.password is not None
        or "@" in parsed.netloc
    ):
        raise HealthCheckTargetError("Health check URL must not contain credentials.")

    if parsed.fragment:
        raise HealthCheckTargetError("Health check URL must not contain fragments.")

    hostname = parsed.hostname
    if not hostname:
        raise HealthCheckTargetError("Health check URL must specify a host.")

    # Reject ambiguous representations such as zone IDs, trailing dots, or non-literal IPs.
    if "%" in hostname or hostname.endswith("."):
        raise HealthCheckTargetError("Ambiguous host representation is not permitted.")

    try:
        ip_obj = ipaddress.ip_address(hostname)
    except ValueError as error:
        raise HealthCheckTargetError(
            "Only explicit literal loopback IP addresses are permitted."
        ) from error

    normalized_ip = ip_obj.compressed
    if normalized_ip not in allowed_hosts or not ip_obj.is_loopback:
        raise HealthCheckTargetError(
            "Health check destination is not in the allowlisted loopback targets."
        )

    # Reject non-canonical IPv4/IPv6 text forms (e.g. 127.000.000.001 or 0:0:0:0:0:0:0:1).
    if hostname != normalized_ip:
        raise HealthCheckTargetError(
            "Ambiguous IP address representation is not permitted."
        )

    try:
        port = parsed.port
    except ValueError as error:
        raise HealthCheckTargetError("Invalid port in health check URL.") from error

    if port is not None and not 1 <= port <= 65535:
        raise HealthCheckTargetError("Health check port must be between 1 and 65535.")

    return url


def validate_expected_status(status: int) -> int:
    """Validate expected HTTP status code."""

    if type(status) is not int or not 100 <= status <= 599:
        raise InputValidationError(
            "expected_status must be an integer between 100 and 599."
        )
    return status


def validate_timeout(timeout_seconds: float) -> float:
    """Validate finite bounded timeout."""

    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or not math.isfinite(timeout_seconds)
        or not 0 < timeout_seconds <= MAX_TIMEOUT_SECONDS
    ):
        raise InputValidationError(
            f"timeout_seconds must be > 0 and <= {MAX_TIMEOUT_SECONDS}."
        )
    return float(timeout_seconds)


class HealthClient:
    """Secure HTTP health-check client for operator-allowlisted endpoints.

    Conservative classification policy:
    - Actual status == expected_status -> PASS
    - Redirect (3xx) or any other HTTP status -> FAIL
    - Timeout, connection failure, or TLS/protocol error -> UNKNOWN
    """

    def __init__(
        self,
        *,
        timeout_seconds: float = 5.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.timeout_seconds = validate_timeout(timeout_seconds)
        timeout = httpx.Timeout(
            self.timeout_seconds,
            connect=min(self.timeout_seconds, 3.0),
            read=self.timeout_seconds,
            write=self.timeout_seconds,
            pool=self.timeout_seconds,
        )
        self._client = httpx.Client(
            timeout=timeout,
            verify=True,
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP client."""

        self._client.close()

    def check_target(self, target: HealthTargetConfig) -> HttpHealthCheckResult:
        """Probe an operator-configured health target without reading response bodies."""

        validated_url = validate_health_url(target.url)
        expected_status = validate_expected_status(target.expected_status)
        timeout_seconds = validate_timeout(target.timeout_seconds)

        checked_at = datetime.now(UTC).isoformat()
        started = time.monotonic()

        try:
            with self._client.stream(
                "GET",
                validated_url,
                timeout=httpx.Timeout(
                    timeout_seconds,
                    connect=min(timeout_seconds, 3.0),
                    read=timeout_seconds,
                ),
            ) as response:
                latency_ms = round((time.monotonic() - started) * 1000.0, 2)
                actual_status = response.status_code

            if 300 <= actual_status < 400:
                return HttpHealthCheckResult(
                    target_name=target.name,
                    url=validated_url,
                    status=CheckStatus.FAIL,
                    expected_status=expected_status,
                    actual_status=actual_status,
                    latency_ms=latency_ms,
                    checked_at=checked_at,
                    error_code="HTTP_REDIRECT_REJECTED",
                    reason=(
                        f"Health endpoint returned redirect status {actual_status}; "
                        "redirects are not permitted."
                    ),
                )

            if actual_status == expected_status:
                return HttpHealthCheckResult(
                    target_name=target.name,
                    url=validated_url,
                    status=CheckStatus.PASS,
                    expected_status=expected_status,
                    actual_status=actual_status,
                    latency_ms=latency_ms,
                    checked_at=checked_at,
                    reason=(
                        f"Health endpoint responded with expected HTTP {actual_status}."
                    ),
                )

            return HttpHealthCheckResult(
                target_name=target.name,
                url=validated_url,
                status=CheckStatus.FAIL,
                expected_status=expected_status,
                actual_status=actual_status,
                latency_ms=latency_ms,
                checked_at=checked_at,
                error_code="HTTP_UNEXPECTED_STATUS",
                reason=(
                    f"Health endpoint returned HTTP {actual_status}, "
                    f"expected {expected_status}."
                ),
            )

        except httpx.TimeoutException:
            latency_ms = round((time.monotonic() - started) * 1000.0, 2)
            return HttpHealthCheckResult(
                target_name=target.name,
                url=validated_url,
                status=CheckStatus.UNKNOWN,
                expected_status=expected_status,
                actual_status=None,
                latency_ms=latency_ms,
                checked_at=checked_at,
                error_code="HTTP_TIMEOUT",
                reason="Health check request timed out; endpoint state is inconclusive.",
            )

        except httpx.RequestError:
            latency_ms = round((time.monotonic() - started) * 1000.0, 2)
            return HttpHealthCheckResult(
                target_name=target.name,
                url=validated_url,
                status=CheckStatus.UNKNOWN,
                expected_status=expected_status,
                actual_status=None,
                latency_ms=latency_ms,
                checked_at=checked_at,
                error_code="HTTP_CONNECTION_ERROR",
                reason="Unable to connect to health endpoint; endpoint state is inconclusive.",
            )

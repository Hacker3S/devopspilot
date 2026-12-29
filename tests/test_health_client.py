from unittest.mock import patch

import httpx
import pytest

from devopspilot.clients.health_client import HealthClient, validate_health_url
from devopspilot.exceptions import HealthCheckTargetError
from devopspilot.models.readiness import CheckStatus, HealthTargetConfig
from devopspilot.tools.readiness_tools import check_application_health


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8080/health",
        "http://127.0.0.1/healthz",
        "https://[::1]:8443/health",
    ],
)
def test_valid_loopback_health_urls_accepted(url: str):
    assert validate_health_url(url) == url


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "http://127.0.0.1:8080/health ",
        "ftp://127.0.0.1:8080/health",
        "file:///etc/passwd",
        "http://user:pass@127.0.0.1:8080/health",
        "http://@127.0.0.1:8080/health",
        "http://127.0.0.1:8080/health#fragment",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1:8080/health",
        "http://192.168.1.10:8080/health",
        "http://8.8.8.8/health",
        "http://0.0.0.0:8080/health",
        "http://localhost:8080/health",
        "http://example.com/health",
        "http://127.000.000.001:8080/health",
        "http://[::1%lo0]:8080/health",
        "http://127.0.0.1.:8080/health",
    ],
)
def test_unauthorized_or_ambiguous_health_urls_rejected(bad_url: str):
    with pytest.raises(HealthCheckTargetError):
        validate_health_url(bad_url)


def test_health_client_security_defaults():
    with HealthClient(timeout_seconds=3.0) as client:
        assert client._client.follow_redirects is False
        assert client._client.trust_env is False


def test_health_client_pass_and_no_body_leak():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text="SUPER_SECRET_BODY_TOKEN",
            headers={"Authorization": "Bearer secret-header"},
        )

    target = HealthTargetConfig(
        name="local-app",
        url="http://127.0.0.1:8080/health",
        expected_status=200,
    )
    with HealthClient(transport=httpx.MockTransport(handler)) as client:
        result = client.check_target(target)

    payload = result.to_dict()
    assert result.status == CheckStatus.PASS
    assert payload["actual_status"] == 200
    assert payload["expected_status"] == 200
    assert payload["latency_ms"] is not None
    assert "SUPER_SECRET_BODY_TOKEN" not in str(payload)
    assert "secret-header" not in str(payload)


def test_health_client_unexpected_status_fails():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    target = HealthTargetConfig(
        name="local-app",
        url="http://127.0.0.1:8080/health",
        expected_status=200,
    )
    with HealthClient(transport=httpx.MockTransport(handler)) as client:
        result = client.check_target(target)

    assert result.status == CheckStatus.FAIL
    assert result.actual_status == 503
    assert result.error_code == "HTTP_UNEXPECTED_STATUS"


def test_health_client_redirect_rejected_as_fail():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/"})

    target = HealthTargetConfig(
        name="local-app",
        url="http://127.0.0.1:8080/health",
        expected_status=200,
    )
    with HealthClient(transport=httpx.MockTransport(handler)) as client:
        result = client.check_target(target)

    assert result.status == CheckStatus.FAIL
    assert result.actual_status == 302
    assert result.error_code == "HTTP_REDIRECT_REJECTED"


def test_health_client_timeout_and_connection_error_are_unknown():
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    def connect_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    target = HealthTargetConfig(
        name="local-app",
        url="http://127.0.0.1:8080/health",
        expected_status=200,
    )

    with HealthClient(transport=httpx.MockTransport(timeout_handler)) as client:
        timeout_res = client.check_target(target)
    assert timeout_res.status == CheckStatus.UNKNOWN
    assert timeout_res.error_code == "HTTP_TIMEOUT"

    with HealthClient(transport=httpx.MockTransport(connect_handler)) as client:
        conn_res = client.check_target(target)
    assert conn_res.status == CheckStatus.UNKNOWN
    assert conn_res.error_code == "HTTP_CONNECTION_ERROR"


def test_check_application_health_mcp_tool():
    target = HealthTargetConfig(
        name="local-app",
        url="http://127.0.0.1:8080/health",
        expected_status=200,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200)

    with (
        patch(
            "devopspilot.tools.readiness_tools.get_health_target", return_value=target
        ),
        patch(
            "devopspilot.tools.readiness_tools.HealthClient",
            return_value=HealthClient(transport=httpx.MockTransport(handler)),
        ),
    ):
        res = check_application_health("local-app")

    assert res.is_error is False
    assert res.structured_content["status"] == "PASS"
    assert res.structured_content["_security"]["source"] == "http_health_check"

    err_res = check_application_health("http://169.254.169.254/latest/meta-data/")
    assert err_res.is_error is True
    assert err_res.structured_content["error"]["code"] == "HEALTH_CHECK_TARGET_ERROR"

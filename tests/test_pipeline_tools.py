import pytest

from devopspilot.tools.pipeline_tools import (
    evaluate_pipeline_status,
)


@pytest.mark.parametrize(
    "total,successful,failed,expected_status,ready",
    [
        (10, 10, 0, "SUCCESS", True),
        (10, 8, 2, "FAILED", False),
        (10, 6, 0, "INCOMPLETE", False),
        (10, 0, 0, "INCOMPLETE", False),
        (10, 0, 10, "FAILED", False),
    ],
)
def test_pipeline_status(total, successful, failed, expected_status, ready):
    result = evaluate_pipeline_status(total, successful, failed)

    assert result["pipeline_status"] == expected_status
    assert result["deployment_ready"] == ready


@pytest.mark.parametrize(
    "total,successful,failed",
    [
        (0, 0, 0),
        (-1, 0, 0),
        (10, -1, 0),
        (10, 0, -1),
        (10, 8, 5),
    ],
)
def test_invalid_pipeline_inputs(total, successful, failed):
    result = evaluate_pipeline_status(total, successful, failed)

    assert "error" in result


def test_success_rate():
    result = evaluate_pipeline_status(10, 8, 2)
    assert result["success_rate"] == 80.0


def test_pending_jobs():
    result = evaluate_pipeline_status(10, 6, 1)
    assert result["pending_jobs"] == 3


def test_success_rate_rounding():
    result = evaluate_pipeline_status(3, 2, 0)
    assert result["success_rate"] == 66.67
